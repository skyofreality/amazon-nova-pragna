using System;
using System.Collections;
using Meta.XR;
using Unity.Collections;
using UnityEngine;
using UnityEngine.UI;
using System.IO;
using System.Linq;
using System.Text;
using TMPro;
using UnityEngine.Networking;

namespace QuestNovaBooking
{
    /// <summary>
    /// Main orchestrator for the restaurant booking workflow
    /// Coordinates all steps from image capture to booking confirmation
    /// </summary>
    public class BookingWorkflowManager : MonoBehaviour
    {
        [Header("Required Components")]
        [SerializeField] private PassthroughCameraAccess cameraAccess;
        [SerializeField] private Canvas uiCanvas;
        [SerializeField] private OVRHand leftHand;
        
        [Header("Audio & Recording")]
        [SerializeField] private int recordingMaximumSeconds = 10;
        
        [Header("UI Prefabs")]
        [SerializeField] private GameObject imageConfirmationCardPrefab;
        [SerializeField] private GameObject bookingProgressCardPrefab;
        [SerializeField] private GameObject confirmationCardPrefab;
        
        private BackendAPIManager _apiManager;
        private AudioSource _audioSource;
        private AudioClip _recordingClip;
        private Texture2D _capturedImage;
        private bool _isRecording;
        private float _recordingTime;
        private bool _wasLeftPinching;
        
        // Booking details (extracted from voice processing)
        private string _restaurantName;
        private string _bookingDate;
        private string _bookingTime;
        private int _partySize;
        private string _restaurantPhone;
        private string _activeBookingId;
        private Coroutine _bookingStatusPollCoroutine;
        
        // UI References
        private GameObject _currentUICard;
        
        // State tracking
        private enum WorkflowState
        {
            Idle,
            InitializingSession,
            ReadyToCapture,
            CapturingImage,
            ConfirmingImage,
            AwaitingVoiceGreeting,
            ListeningForInput,
            ProcessingVoice,
            AwaitingConfirmation,
            ExecutingBooking,
            AwaitingPhoneConfirmation,
            Completed,
            Failed
        }
        
        private WorkflowState _currentState = WorkflowState.Idle;
        
        private void Awake()
        {
            _apiManager = BackendAPIManager.Instance;
            if (_apiManager == null)
            {
                var apiBo = new GameObject("BackendAPIManager");
                _apiManager = apiBo.AddComponent<BackendAPIManager>();
            }
            
            // Setup audio source for recording
            if (!gameObject.TryGetComponent(out _audioSource))
            {
                _audioSource = gameObject.AddComponent<AudioSource>();
            }
        }
        
        private void Start()
        {
            Debug.Log("BookingWorkflowManager START on device");
            ShowErrorUI("BOOT OK (temporary)"); // just to prove UI renders
            
            InitializeWorkflow();
        }
        
        private void Update()
        {
            // Check for input gestures
            bool leftTriggerPressed = OVRInput.GetDown(OVRInput.Button.PrimaryIndexTrigger);
            bool leftPinchPressed = GetLeftIndexPinchDown();
            if (leftTriggerPressed || leftPinchPressed)
            {
                HandleCaptureGesture();
            }
            
            if (OVRInput.GetDown(OVRInput.Button.Start))
            {
                ToggleRecording();
            }
            
            // Track recording time
            if (_isRecording)
            {
                _recordingTime += Time.deltaTime;
                if (_recordingTime >= recordingMaximumSeconds)
                {
                    EndRecording();
                }
            }
        }

        private bool GetLeftIndexPinchDown()
        {
            if (!TryResolveLeftHand(out var hand) || !hand.IsTracked)
            {
                _wasLeftPinching = false;
                return false;
            }

            bool isPinching = hand.GetFingerIsPinching(OVRHand.HandFinger.Index);
            bool pinchDown = isPinching && !_wasLeftPinching;
            _wasLeftPinching = isPinching;
            return pinchDown;
        }
        
        // ==================== WORKFLOW STEPS ====================
        
        private void InitializeWorkflow()
        {
            _currentState = WorkflowState.InitializingSession;
            Debug.Log("Initializing booking workflow...");
            
            StartCoroutine(_apiManager.InitializeSession(OnSessionInitialized));
        }
        
        private void OnSessionInitialized(string sessionId)
        {
            if (sessionId == null)
            {
                _currentState = WorkflowState.Failed;
                ShowErrorUI("Failed to initialize session");
                return;
            }
            
            _currentState = WorkflowState.ReadyToCapture;
            Debug.Log($"Session ready: {sessionId}");
            ShowReadyUI();
        }
        
        // ==================== IMAGE CAPTURE ====================
        
        private void HandleCaptureGesture()
        {
            if (_currentState != WorkflowState.ReadyToCapture)
                return;
            
            _currentState = WorkflowState.CapturingImage;
            CaptureImage();
        }
        
        private void CaptureImage()
        {
            StartCoroutine(CaptureImageCoroutine());
        }
        
        private IEnumerator CaptureImageCoroutine()
        {
            // Get frame from passthrough camera
            if (!TryResolveCameraAccess(out var access) || !access.IsPlaying)
            {
                _capturedImage = CreateFallbackTexture();
            }
            else
            {
                yield return new WaitForEndOfFrame();
                _capturedImage = CapturePassthroughFrame(access);
            }
            
            if (_capturedImage == null)
            {
                _currentState = WorkflowState.Failed;
                ShowErrorUI("Failed to capture image");
                yield break;
            }
            
            _currentState = WorkflowState.ConfirmingImage;
            ShowImageConfirmationUI();
        }
        
        private void OnImageConfirmed()
        {
            StartCoroutine(UploadImage());
        }
        
        private void OnImageRetake()
        {
            _currentState = WorkflowState.ReadyToCapture;
            CloseCurrentUI();
            Debug.Log("Retaking image...");
        }
        
        private IEnumerator UploadImage()
        {
            var imageBytes = _capturedImage.EncodeToJPG();
            if (imageBytes == null)
            {
                _currentState = WorkflowState.Failed;
                ShowErrorUI("Failed to encode image");
                yield break;
            }
            
            // Save locally
            SaveImageLocally(imageBytes);
            
            // Upload to backend
            yield return _apiManager.StartCoroutine(
                _apiManager.UploadImage(imageBytes, "unknown", OnImageUploaded)
            );
        }
        
        private void OnImageUploaded(ImageUploadResponse response)
        {
            if (response == null)
            {
                _currentState = WorkflowState.Failed;
                ShowErrorUI("Failed to upload image");
                return;
            }
            
            _currentState = WorkflowState.AwaitingVoiceGreeting;
            CloseCurrentUI();
            ShowImageReceivedUI(response.image_url);
            
            // Get voice greeting
            StartCoroutine(_apiManager.GetVoiceGreeting(OnVoiceGreetingReceived));
        }

        // ==================== VOICE INTERACTION ====================

        private void OnVoiceGreetingReceived(VoiceResponse response) {
            if (response == null) {
                _currentState = WorkflowState.Failed;
                ShowErrorUI("Failed to get voice greeting");
                return;
            }

            Debug.Log($"Voice Greeting: {response.greeting_text}");

            // Play greeting audio
            PlayAudio(response.audio);

            // Move into listening after a short delay
            StartCoroutine(BeginListeningAfterDelay(2f));
        }

        private IEnumerator BeginListeningAfterDelay(float seconds) {
            yield return new WaitForSeconds(seconds);

            _currentState = WorkflowState.ListeningForInput;
            ShowListeningUI();
            StartRecording();
        }

        private void ToggleRecording()
        {
            if (_currentState == WorkflowState.ListeningForInput)
            {
                if (_isRecording)
                {
                    EndRecording();
                }
                else
                {
                    StartRecording();
                }
            }
            else if (_currentState == WorkflowState.AwaitingConfirmation)
            {
                if (_isRecording)
                {
                    EndRecording();
                }
                else
                {
                    StartRecording();
                }
            }
        }
        
        private void StartRecording()
        {
            if (_isRecording)
                return;
            
            _isRecording = true;
            _recordingTime = 0;
            
            var device = Microphone.devices.Length > 0 ? Microphone.devices[0] : null;
            _recordingClip = Microphone.Start(device, false, recordingMaximumSeconds, 44100);
            
            Debug.Log("Recording started...");
            UpdateUIRecordingState(true);
        }
        
        private void EndRecording()
        {
            if (!_isRecording)
                return;
            
            _isRecording = false;
            Microphone.End(null);
            
            Debug.Log("Recording ended");
            UpdateUIRecordingState(false);
            
            // Process recorded audio
            if (_recordingClip)
            {
                ProcessRecordedAudio();
            }
        }

        private void ProcessRecordedAudio() {
            ShowProcessingUI("Processing voice...");

            var audioBytes = WavUtility.FromAudioClip(_recordingClip);

            // Route based on workflow state
            if (_currentState == WorkflowState.AwaitingConfirmation) {
                _currentState = WorkflowState.ProcessingVoice;
                StartCoroutine(_apiManager.SendConfirmation(audioBytes, OnConfirmationReceived));
            } else if (_currentState == WorkflowState.AwaitingPhoneConfirmation) {
                _currentState = WorkflowState.ProcessingVoice;
                StartCoroutine(_apiManager.SendConfirmation(audioBytes, OnPhoneConfirmationReceived));
            } else {
                _currentState = WorkflowState.ProcessingVoice;
                StartCoroutine(_apiManager.SendVoiceInput(audioBytes, 1, OnVoiceProcessed));
            }
        }

        private void OnVoiceProcessed(VoiceProcessResponse response)
        {
            if (response == null)
            {
                _currentState = WorkflowState.Failed;
                ShowErrorUI("Failed to process voice");
                return;
            }
            
            Debug.Log($"Transcription: {response.transcription}");
            Debug.Log($"Slots Complete: {response.slots_complete}");
            
            // Store booking details from response
            _restaurantName = response.restaurant_name;
            _bookingDate = response.date;
            _bookingTime = response.time;
            _partySize = response.party_size;
            
            Debug.Log($"[Booking] Extracted: {_restaurantName} on {_bookingDate} at {_bookingTime} for {_partySize} people");
            
            if (response.slots_complete)
            {
                // All booking information collected - ask for confirmation
                _currentState = WorkflowState.AwaitingConfirmation;
                PlayAudio(response.response_audio);
                ShowConfirmationUI();
                StartRecording();
            }
            else
            {
                // More information needed
                PlayAudio(response.response_audio);
                _currentState = WorkflowState.ListeningForInput;
                ShowListeningUI();
                StartRecording();
            }
        }
        
        private void OnConfirmationReceived(ConfirmationResponse response)
        {
            if (response == null)
            {
                ShowErrorUI("Failed to process confirmation");
                return;
            }
            
            if (response.confirmed)
            {
                _currentState = WorkflowState.ExecutingBooking;
                CloseCurrentUI();
                ShowProcessingUI("Booking your table...");
                Debug.Log($"[Booking] Confirmed! Executing booking with: {_restaurantName}, {_bookingDate}, {_bookingTime}, {_partySize} people");
                StartCoroutine(_apiManager.ExecuteBooking(
                    _restaurantName,
                    _bookingDate,
                    _bookingTime,
                    _partySize,
                    OnBookingExecuted
                ));
            }
            else
            {
                _currentState = WorkflowState.ListeningForInput;
                PlayAudio(response.response_audio);
                ShowListeningUI();
                StartRecording();
            }
        }
        
        private void OnPhoneConfirmationReceived(ConfirmationResponse response)
        {
            if (response == null)
            {
                ShowErrorUI("Failed to process phone confirmation");
                return;
            }
            
            if (response.confirmed)
            {
                _currentState = WorkflowState.ExecutingBooking;
                CloseCurrentUI();
                ShowProcessingUI("Calling restaurant to book...");
                Debug.Log($"[Phone Booking] User confirmed. Waiting for backend phone status updates...");

                if (!string.IsNullOrEmpty(_activeBookingId))
                {
                    StartPhoneBookingStatusPolling(_activeBookingId);
                }
                else
                {
                    _currentState = WorkflowState.Failed;
                    ShowErrorUI("No booking id found for phone fallback.");
                }
            }
            else
            {
                _currentState = WorkflowState.Completed;
                Debug.Log("[Phone Booking] User declined phone booking");
                ShowErrorUI("Phone booking cancelled");
            }
        }
        
        private IEnumerator CompletePhoneBooking()
        {
            yield return new WaitForSeconds(3f);
            _currentState = WorkflowState.Completed;
            ShowFinalSuccessUI($"Restaurant will confirm your booking at {_restaurantPhone}");
        }
        
        // ==================== BOOKING EXECUTION ====================
        
        private void OnBookingExecuted(BookingExecuteResponse response)
        {
            if (response == null)
            {
                _currentState = WorkflowState.Failed;
                ShowErrorUI("Failed to complete booking automation");
                Debug.LogError("[Booking] Response was null");
                return;
            }
            
            Debug.Log($"[Booking] Response Status: {response.status}");
            Debug.Log($"[Booking] Message: {response.message}");
            _activeBookingId = response.booking_id;
            
            if (response.status == "SUCCESS")
            {
                Debug.Log("[Booking] Booking successful!");
                _currentState = WorkflowState.Completed;
                
                // Show success confirmation
                CloseCurrentUI();
                ShowFinalSuccessUI($"Confirmed at {response.restaurant}!\n{response.confirmation}\n\nConfirmation email has been sent.");
            }
            else if (response.status == "FAILED_USE_PHONE")
            {
                Debug.Log("[Booking] Web booking failed. Evaluating phone fallback result...");
                _restaurantPhone = response.restaurant_phone;

                bool callSubmitted = response.call_result != null &&
                                     string.Equals(response.call_result.status, "SUBMITTED", StringComparison.OrdinalIgnoreCase) &&
                                     !string.IsNullOrEmpty(response.call_result.call_sid);

                if (callSubmitted)
                {
                    string callSid = response.call_result.call_sid;
                    _currentState = WorkflowState.ExecutingBooking;
                    CloseCurrentUI();
                    ShowPhoneCallUI(
                        $"We're now calling {response.restaurant} to complete your reservation.\n" +
                        "Please wait while we confirm your booking."
                    );
                    Debug.Log($"[Phone Fallback] Call submitted successfully. SID: {callSid}");
                    StartPhoneBookingStatusPolling(response.booking_id);
                }
                else
                {
                    string failureReason =
                        (response.call_result != null && !string.IsNullOrEmpty(response.call_result.reason))
                            ? response.call_result.reason
                            : (!string.IsNullOrEmpty(response.message) ? response.message : "Could not start fallback call.");

                    Debug.LogError($"[Phone Fallback] Call submission failed: {failureReason}");
                    _currentState = WorkflowState.Failed;
                    var friendlyMessage = "We couldn't start the phone booking right now.\nPlease try again in a moment.";
                    if (!string.IsNullOrEmpty(_restaurantPhone))
                    {
                        friendlyMessage += $"\n\nYou can also call directly:\n{_restaurantPhone}";
                    }
                    ShowErrorUI(friendlyMessage);
                }
            }
            else
            {
                Debug.Log($"[Booking] Booking failed: {response.message}");
                _currentState = WorkflowState.Failed;
                ShowErrorUI($"Booking failed: {response.message}");
            }
        }

        private void StartPhoneBookingStatusPolling(string bookingId)
        {
            if (string.IsNullOrEmpty(bookingId))
            {
                _currentState = WorkflowState.Failed;
                ShowErrorUI("Missing booking ID for status polling.");
                return;
            }

            if (_bookingStatusPollCoroutine != null)
            {
                StopCoroutine(_bookingStatusPollCoroutine);
            }

            _bookingStatusPollCoroutine = StartCoroutine(PollPhoneBookingStatus(bookingId));
        }

        private IEnumerator PollPhoneBookingStatus(string bookingId)
        {
            const int maxAttempts = 30; // 30 x 4s = ~2 minutes
            const float pollIntervalSeconds = 4f;

            for (int attempt = 1; attempt <= maxAttempts; attempt++)
            {
                BookingStatusResponse statusResponse = null;
                yield return StartCoroutine(_apiManager.GetBookingStatus(bookingId, res => statusResponse = res));

                if (statusResponse == null)
                {
                    Debug.LogWarning($"[Phone Fallback] Poll {attempt}/{maxAttempts}: no status response");
                    ShowPhoneCallUI(
                        "We're still trying to reach the restaurant.\n" +
                        "Please hold on..."
                    );
                    yield return new WaitForSeconds(pollIntervalSeconds);
                    continue;
                }

                var backendStatus = (statusResponse.status ?? "").ToUpperInvariant();
                Debug.Log($"[Phone Fallback] Poll {attempt}/{maxAttempts}: booking_status={backendStatus}");

                if (backendStatus == "CONFIRMED" || backendStatus == "SUCCESS")
                {
                    _currentState = WorkflowState.Completed;
                    _bookingStatusPollCoroutine = null;

                    var confirmationNumber = string.IsNullOrEmpty(statusResponse.confirmation_number)
                        ? "PHONE_CONFIRMED"
                        : statusResponse.confirmation_number;

                    ShowFinalSuccessUI(
                        "Your reservation is confirmed!\n" +
                        $"Confirmation: {confirmationNumber}"
                    );
                    yield break;
                }

                if (backendStatus == "FAILED")
                {
                    _currentState = WorkflowState.Failed;
                    _bookingStatusPollCoroutine = null;
                    var failureMessage = "We couldn't confirm your booking by phone.\nPlease try again.";
                    if (!string.IsNullOrEmpty(_restaurantPhone))
                    {
                        failureMessage += $"\n\nYou can also call directly:\n{_restaurantPhone}";
                    }
                    ShowErrorUI(failureMessage);
                    yield break;
                }

                ShowPhoneCallUI(
                    BuildUserFacingPhoneStatus(backendStatus, attempt, maxAttempts)
                );

                yield return new WaitForSeconds(pollIntervalSeconds);
            }

            _currentState = WorkflowState.Failed;
            _bookingStatusPollCoroutine = null;
            var timeoutMessage = "This is taking longer than expected.\nWe couldn't confirm the booking yet.";
            if (!string.IsNullOrEmpty(_restaurantPhone))
            {
                timeoutMessage += $"\n\nYou can also call directly:\n{_restaurantPhone}";
            }
            ShowErrorUI(timeoutMessage);
        }

        private string BuildUserFacingPhoneStatus(string backendStatus, int attempt, int maxAttempts)
        {
            switch (backendStatus)
            {
                case "CALL_IN_PROGRESS":
                case "IN_PROGRESS":
                    return "We're speaking with the restaurant now.\nPlease hold on...";
                case "PENDING":
                case "PENDING_AUTOMATION":
                    return "Your request is being processed.\nPlease wait...";
                default:
                    return
                        "We're finalizing your phone booking.\n" +
                        $"Please wait... ({attempt}/{maxAttempts})";
            }
        }
        
        private void OnBookingConfirmed(BookingConfirmResponse response)
        {
            if (response == null)
            {
                ShowErrorUI("Failed to confirm booking");
                return;
            }
            
            CloseCurrentUI();
            ShowFinalConfirmationUI(response);
        }

        // ==================== UI METHODS ====================

        private void ShowReadyUI() {
            CloseCurrentUI();
            _currentUICard = CreateFullScreenTMPText(
                "ReadyCard",
                "👆 Pinch to capture image\n▶ Start to record voice"
            ).gameObject;
        }


        private void ShowImageConfirmationUI()
        {
            CloseCurrentUI();
            var card = Instantiate(imageConfirmationCardPrefab, uiCanvas.transform);
            _currentUICard = card;
            
            // Setup buttons
            var confirmBtn = card.transform.Find("ConfirmButton")?.GetComponent<Button>();
            var retakeBtn = card.transform.Find("RetakeButton")?.GetComponent<Button>();
            
            if (confirmBtn)
                confirmBtn.onClick.AddListener(OnImageConfirmed);
            if (retakeBtn)
                retakeBtn.onClick.AddListener(OnImageRetake);
        }
        
        private void ShowImageReceivedUI(string imageUrl)
        {
            CloseCurrentUI();
            var card = Instantiate(new GameObject(), uiCanvas.transform);
            card.name = "ImageReceivedCard";
            _currentUICard = card;
            
            var text = card.AddComponent<Text>();
            text.text = "✓ Image Received\nListening for instructions...";
            text.font = Resources.GetBuiltinResource<Font>("Arial.ttf");
            text.fontSize = 40;
            text.alignment = TextAnchor.MiddleCenter;
            text.color = Color.white;
            
            var rt = card.GetComponent<RectTransform>();
            rt.anchorMin = Vector2.zero;
            rt.anchorMax = Vector2.one;
            rt.offsetMin = Vector2.zero;
            rt.offsetMax = Vector2.zero;
        }

        private void ShowListeningUI() {
            CloseCurrentUI();
            var tmp = CreateFullScreenTMPText(
                "ListeningCard",
                "🎤 Listening...\n[Start] to toggle recording"
            );
            tmp.color = Color.cyan;
            _currentUICard = tmp.gameObject;
        }

        private void ShowConfirmationUI()
        {
            CloseCurrentUI();
            var card = Instantiate(new GameObject(), uiCanvas.transform);
            card.name = "ConfirmationCard";
            _currentUICard = card;
            
            var text = card.AddComponent<Text>();
            text.text = "Say 'Yes' to confirm or 'No' to change\n[Start] to toggle recording";
            text.font = Resources.GetBuiltinResource<Font>("Arial.ttf");
            text.fontSize = 40;
            text.alignment = TextAnchor.MiddleCenter;
            text.color = Color.yellow;
            
            var rt = card.GetComponent<RectTransform>();
            rt.anchorMin = Vector2.zero;
            rt.anchorMax = Vector2.one;
            rt.offsetMin = Vector2.zero;
            rt.offsetMax = Vector2.zero;
        }

        private void ShowProcessingUI(string message) {
            CloseCurrentUI();
            _currentUICard = CreateFullScreenTMPText(
                "ProcessingCard",
                $"⏳ {message}"
            ).gameObject;
        }

        private void ShowFinalConfirmationUI(BookingConfirmResponse response) {
            var card = Instantiate(confirmationCardPrefab, uiCanvas.transform);
            _currentUICard = card;

            var detailsText = card.transform.Find("DetailsText")?.GetComponent<TMP_Text>();
            if (detailsText) {
                detailsText.text =
                    "✓ Booking Confirmed!\n\n" +
                    $"Email: {response.user_email}\n" +
                    "Confirmation sent!";
            }
        }

        private void ShowFinalSuccessUI(string message) {
            CloseCurrentUI();
            var tmp = CreateFullScreenTMPText("SuccessCard", $"✓ Booking Confirmed!\n\n{message}");
            tmp.color = Color.green;
            _currentUICard = tmp.gameObject;
        }

        private void ShowPhoneFallbackUI(string message, string restaurantPhone) {
            CloseCurrentUI();
            var fallbackText = $"📞 Phone Fallback Required\n\n{message}";
            if (!string.IsNullOrEmpty(restaurantPhone)) {
                fallbackText += $"\n\nDial: {restaurantPhone}";
            }
            var tmp = CreateFullScreenTMPText("PhoneFallbackCard", fallbackText);
            tmp.color = new Color(1f, 0.65f, 0f); // Orange
            _currentUICard = tmp.gameObject;
        }

        private void ShowPhoneCallUI(string message) {
            CloseCurrentUI();
            var tmp = CreateFullScreenTMPText("PhoneCallCard", $"📱 {message}");
            tmp.color = new Color(0f, 0.7f, 1f); // Light blue
            _currentUICard = tmp.gameObject;
        }

        private void ShowErrorUI(string error) {
            CloseCurrentUI();
            var tmp = CreateFullScreenTMPText("ErrorCard", $"❌ Error\n{error}");
            tmp.color = Color.red;
            _currentUICard = tmp.gameObject;
        }

        private void UpdateUIRecordingState(bool isRecording) {
            if (!_currentUICard) return;

            var allTexts = _currentUICard.GetComponentsInChildren<TMP_Text>(true);
            foreach (var t in allTexts) {
                if (isRecording) t.color = Color.red;
            }
        }

        private void CloseCurrentUI()
        {
            if (_currentUICard)
            {
                Destroy(_currentUICard);
                _currentUICard = null;
            }
        }
        
        // ==================== UTILITY METHODS ====================
        
        private bool TryResolveCameraAccess(out PassthroughCameraAccess access)
        {
            access = cameraAccess ? cameraAccess : FindAnyObjectByType<PassthroughCameraAccess>(FindObjectsInactive.Include);
            cameraAccess = access;
            return access;
        }

        private bool TryResolveLeftHand(out OVRHand hand)
        {
            hand = leftHand
                ? leftHand
                : FindObjectsOfType<OVRHand>(true).FirstOrDefault(h => h.GetHand() == OVRPlugin.Hand.HandLeft);
            leftHand = hand;
            return hand;
        }
        
        private Texture2D CapturePassthroughFrame(PassthroughCameraAccess access)
        {
            var resolution = access.CurrentResolution;
            if (resolution == Vector2Int.zero)
                return null;
            
            var colors = access.GetColors();
            if (!colors.IsCreated)
                return null;
            
            var texture = new Texture2D(resolution.x, resolution.y, TextureFormat.RGBA32, false);
            texture.SetPixelData(colors, 0);
            texture.Apply();
            return texture;
        }
        
        private Texture2D CreateFallbackTexture()
        {
            var texture = new Texture2D(512, 512, TextureFormat.RGB24, false);
            var fillColor = Color.gray;
            var fillPixels = Enumerable.Repeat(fillColor, 512 * 512).ToArray();
            texture.SetPixels(fillPixels);
            texture.Apply();
            return texture;
        }
        
        private void SaveImageLocally(byte[] imageBytes)
        {
            try
            {
                var folder = Path.Combine(Application.persistentDataPath, "captures");
                Directory.CreateDirectory(folder);
                var filename = $"capture_{DateTime.UtcNow:yyyyMMdd_HHmmss}.jpg";
                var path = Path.Combine(folder, filename);
                File.WriteAllBytes(path, imageBytes);
                Debug.Log($"Saved: {path}");
            }
            catch (System.Exception e)
            {
                Debug.LogError($"Save failed: {e}");
            }
        }
        
        private void PlayAudio(string audioBase64)
        {
            if (string.IsNullOrWhiteSpace(audioBase64))
            {
                Debug.LogWarning("No audio data returned from backend.");
                return;
            }

            byte[] audioBytes;
            try
            {
                audioBytes = Convert.FromBase64String(audioBase64);
            }
            catch (Exception e)
            {
                Debug.LogError($"Audio base64 decode failed: {e.Message}");
                return;
            }

            if (audioBytes == null || audioBytes.Length < 4)
            {
                Debug.LogWarning("Audio data is empty or invalid.");
                return;
            }

            // Skip placeholder bytes from backend when TTS is disabled
            var asciiPreview = Encoding.ASCII.GetString(audioBytes);
            if (asciiPreview.StartsWith("AUDIO_DATA_PLACEHOLDER", StringComparison.Ordinal))
            {
                Debug.LogWarning("Backend returned placeholder audio (TTS disabled).");
                return;
            }

            var audioType = IsMp3Header(audioBytes) ? AudioType.MPEG : AudioType.WAV;
            var extension = audioType == AudioType.MPEG ? ".mp3" : ".wav";

            var filePath = Path.Combine(Application.persistentDataPath, $"tts_{Guid.NewGuid():N}{extension}");
            File.WriteAllBytes(filePath, audioBytes);

            StartCoroutine(LoadAndPlayAudio(filePath, audioType));
        }

        private IEnumerator LoadAndPlayAudio(string filePath, AudioType audioType)
        {
            using var www = UnityWebRequestMultimedia.GetAudioClip("file://" + filePath, audioType);
            yield return www.SendWebRequest();

            if (www.result == UnityWebRequest.Result.Success)
            {
                var audioClip = DownloadHandlerAudioClip.GetContent(www);
                _audioSource.clip = audioClip;
                _audioSource.Play();
            }
            else
            {
                Debug.LogError($"Audio load failed: {www.error}");
            }

            try
            {
                File.Delete(filePath);
            }
            catch (Exception e)
            {
                Debug.LogWarning($"Failed to delete temp audio file: {e.Message}");
            }
        }

        private static bool IsMp3Header(byte[] data)
        {
            if (data.Length < 3)
            {
                return false;
            }

            // MP3 can start with ID3 tag or MPEG frame sync
            var hasId3 = data[0] == 0x49 && data[1] == 0x44 && data[2] == 0x33; // "ID3"
            var hasFrameSync = data[0] == 0xFF && (data[1] & 0xE0) == 0xE0;
            return hasId3 || hasFrameSync;
        }

        private TMP_Text CreateFullScreenTMPText(string name, string message) {
            var go = new GameObject(name);
            go.transform.SetParent(uiCanvas.transform, false);

            var tmp = go.AddComponent<TextMeshProUGUI>();
            tmp.text = message;
            tmp.fontSize = 40;
            tmp.alignment = TextAlignmentOptions.Center;
            tmp.color = Color.white;
            tmp.textWrappingMode = TextWrappingModes.Normal;

            var rt = go.GetComponent<RectTransform>();
            rt.anchorMin = Vector2.zero;
            rt.anchorMax = Vector2.one;
            rt.offsetMin = Vector2.zero;
            rt.offsetMax = Vector2.zero;

            return tmp;
        }

    }
}
