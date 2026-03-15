using System;
using System.Text;
using UnityEngine;
using OVRSimpleJSON;
using UnityEngine.Events;
using System.Collections;
using UnityEngine.Networking;
using System.Collections.Generic;

namespace QuestNovaBooking
{
    /// <summary>
    /// Backend API Communication Manager
    /// Handles all HTTP requests to the Nova Booking backend
    /// </summary>
    public class BackendAPIManager : MonoBehaviour
    {
        [Header("Backend Configuration")]
        [SerializeField] private string backendUrl = "http://localhost:5000/api";
        
        private string _sessionId;
        
        public string SessionId
        {
            get => _sessionId;
            set => _sessionId = value;
        }
        
        public static BackendAPIManager Instance { get; private set; }
        
        private void Awake()
        {
            if (Instance != null && Instance != this)
            {
                Destroy(gameObject);
                return;
            }
            Instance = this;
            DontDestroyOnLoad(gameObject);
        }
        
        /// <summary>
        /// Initialize session with backend
        /// </summary>
        public IEnumerator InitializeSession(System.Action<string> callback)
        {
            string normalizedBaseUrl = backendUrl.TrimEnd('/');
            string url = $"{normalizedBaseUrl}/session/start";

            if (Application.platform == RuntimePlatform.Android &&
                (normalizedBaseUrl.Contains("localhost", StringComparison.OrdinalIgnoreCase) ||
                 normalizedBaseUrl.Contains("127.0.0.1", StringComparison.OrdinalIgnoreCase)))
            {
                Debug.LogWarning("[BackendAPI] Android build is using localhost. On Quest device, localhost points to the headset itself. Use your PC LAN IP or a public tunnel URL.");
            }
            
            using (var request = new UnityWebRequest(url, "POST"))
            {
                request.downloadHandler = new DownloadHandlerBuffer();
                request.SetRequestHeader("Content-Type", "application/json");
                
                yield return request.SendWebRequest();
                
                if (request.result == UnityWebRequest.Result.Success)
                {
                    var response = JSON.Parse(request.downloadHandler.text);
                    var parsedSessionId = response?["session_id"]?.Value;

                    if (string.IsNullOrWhiteSpace(parsedSessionId))
                    {
                        Debug.LogError($"Session init failed: backend returned success but no session_id. URL: {url} | Body: {request.downloadHandler.text}");
                        callback?.Invoke(null);
                    }
                    else
                    {
                        _sessionId = parsedSessionId;
                        Debug.Log($"Session initialized: {_sessionId}");
                        callback?.Invoke(_sessionId);
                    }
                }
                else
                {
                    Debug.LogError(
                        $"Session init failed: {request.error} | HTTP {request.responseCode} | URL: {url} | Body: {request.downloadHandler.text}"
                    );
                    callback?.Invoke(null);
                }
            }
        }
        
        /// <summary>
        /// Upload captured image to backend
        /// </summary>
        public IEnumerator UploadImage(byte[] imageBytes, string location = "unknown", System.Action<ImageUploadResponse> callback = null)
        {
            string url = $"{backendUrl}/image/upload";
            string base64Image = Convert.ToBase64String(imageBytes);
            
            var payload = new ImageUploadPayload
            {
                session_id = _sessionId,
                image_data = base64Image,
                timestamp = System.DateTime.UtcNow.ToString("O"),
                metadata = new { location_label = location }
            };
            
            string jsonPayload = JsonUtility.ToJson(payload);
            
            using (var request = new UnityWebRequest(url, "POST"))
            {
                var bodyRaw = Encoding.UTF8.GetBytes(jsonPayload);
                request.uploadHandler = new UploadHandlerRaw(bodyRaw);
                request.downloadHandler = new DownloadHandlerBuffer();
                request.SetRequestHeader("Content-Type", "application/json");
                
                yield return request.SendWebRequest();
                
                if (request.result == UnityWebRequest.Result.Success)
                {
                    var responseJson = JSON.Parse(request.downloadHandler.text);
                    var response = new ImageUploadResponse
                    {
                        image_id = responseJson["image_id"].Value,
                        image_url = responseJson["image_url"].Value,
                        status = responseJson["status"].Value,
                        restaurant_extracted = responseJson["restaurant_extracted"].Value
                    };
                    Debug.Log($"Image uploaded: {response.image_id}");
                    callback?.Invoke(response);
                }
                else
                {
                    Debug.LogError($"Image upload failed: {request.responseCode} | {request.error}");
                    Debug.LogError($"Body: {request.downloadHandler.text}");

                    callback?.Invoke(null);
                }
            }
        }
        
        /// <summary>
        /// Get initial voice greeting from Nova Sonic
        /// </summary>
        public IEnumerator GetVoiceGreeting(System.Action<VoiceResponse> callback)
        {
            string url = $"{backendUrl}/voice/greet";
            var payload = new SessionPayload { session_id = _sessionId };
            string jsonPayload = JsonUtility.ToJson(payload);

            using (var request = new UnityWebRequest(url, "POST"))
            {
                var bodyRaw = Encoding.UTF8.GetBytes(jsonPayload);
                request.uploadHandler = new UploadHandlerRaw(bodyRaw);
                request.downloadHandler = new DownloadHandlerBuffer();
                request.SetRequestHeader("Content-Type", "application/json");
                
                yield return request.SendWebRequest();
                
                if (request.result == UnityWebRequest.Result.Success)
                {
                    var responseJson = JSON.Parse(request.downloadHandler.text);
                    var response = new VoiceResponse
                    {
                        greeting_text = responseJson["greeting_text"].Value,
                        audio = responseJson["audio"].Value
                    };
                    callback?.Invoke(response);
                }
                else
                {
                    Debug.LogError($"Voice greeting failed: {request.error}");
                    callback?.Invoke(null);
                }
            }
        }
        
        /// <summary>
        /// Send voice input to backend for processing
        /// </summary>
        public IEnumerator SendVoiceInput(byte[] audioBytes, int attempt = 1, System.Action<VoiceProcessResponse> callback = null)
        {
            string url = $"{backendUrl}/voice/input";
            string base64Audio = Convert.ToBase64String(audioBytes);
            
            var payload = new VoiceInputPayload
            {
                session_id = _sessionId,
                audio_data = base64Audio,
                attempt = attempt
            };
            
            string jsonPayload = JsonUtility.ToJson(payload);
            
            using (var request = new UnityWebRequest(url, "POST"))
            {
                var bodyRaw = Encoding.UTF8.GetBytes(jsonPayload);
                request.uploadHandler = new UploadHandlerRaw(bodyRaw);
                request.downloadHandler = new DownloadHandlerBuffer();
                request.SetRequestHeader("Content-Type", "application/json");
                
                yield return request.SendWebRequest();
                
                if (request.result == UnityWebRequest.Result.Success)
                {
                    var responseJson = JSON.Parse(request.downloadHandler.text);
                    var response = new VoiceProcessResponse
                    {
                        transcription = responseJson["transcription"].Value,
                        slots_complete = responseJson["slots_complete"].AsBool,
                        response_text = responseJson["response_text"].Value,
                        response_audio = responseJson["response_audio"].Value
                    };
                    callback?.Invoke(response);
                }
                else
                {
                    Debug.LogError($"Voice input failed: {request.error}");
                    callback?.Invoke(null);
                }
            }
        }
        
        /// <summary>
        /// Send confirmation response (Yes/No)
        /// </summary>
        public IEnumerator SendConfirmation(byte[] audioBytes, System.Action<ConfirmationResponse> callback = null)
        {
            string url = $"{backendUrl}/voice/confirm";
            string base64Audio = Convert.ToBase64String(audioBytes);
            
            var payload = new VoiceInputPayload
            {
                session_id = _sessionId,
                audio_data = base64Audio,
                attempt = 1
            };
            
            string jsonPayload = JsonUtility.ToJson(payload);
            
            using (var request = new UnityWebRequest(url, "POST"))
            {
                var bodyRaw = Encoding.UTF8.GetBytes(jsonPayload);
                request.uploadHandler = new UploadHandlerRaw(bodyRaw);
                request.downloadHandler = new DownloadHandlerBuffer();
                request.SetRequestHeader("Content-Type", "application/json");
                
                yield return request.SendWebRequest();
                
                if (request.result == UnityWebRequest.Result.Success)
                {
                    var responseJson = JSON.Parse(request.downloadHandler.text);
                    var response = new ConfirmationResponse
                    {
                        transcription = responseJson["transcription"].Value,
                        confirmed = responseJson["confirmed"].AsBool,
                        response_text = responseJson["response_text"].Value,
                        response_audio = responseJson["response_audio"].Value
                    };
                    callback?.Invoke(response);
                }
                else
                {
                    Debug.LogError($"Confirmation failed: {request.error}");
                    callback?.Invoke(null);
                }
            }
        }
        
        /// <summary>
        /// Execute booking automation with restaurant details
        /// </summary>
        public IEnumerator ExecuteBooking(
            string restaurantName,
            string date,
            string time,
            int partySize,
            System.Action<BookingExecuteResponse> callback = null)
        {
            string url = $"{backendUrl}/booking/execute";
            var payload = new BookingExecutePayload
            {
                session_id = _sessionId,
                restaurant_name = restaurantName,
                date = date,
                time = time,
                party_size = partySize
            };
            string jsonPayload = JsonUtility.ToJson(payload);
            Debug.Log($"[Booking] Sending request with: {restaurantName} on {date} at {time} for {partySize} people");
            Debug.Log($"[Booking] Payload: {jsonPayload}");

            using (var request = new UnityWebRequest(url, "POST"))
            {
                var bodyRaw = Encoding.UTF8.GetBytes(jsonPayload);
                request.uploadHandler = new UploadHandlerRaw(bodyRaw);
                request.downloadHandler = new DownloadHandlerBuffer();
                request.SetRequestHeader("Content-Type", "application/json");
                
                yield return request.SendWebRequest();
                
                if (request.result == UnityWebRequest.Result.Success)
                {
                    var responseJson = JSON.Parse(request.downloadHandler.text);
                    var callResultJson = responseJson["call_result"];

                    var callResult = new PhoneCallResult
                    {
                        status = callResultJson["status"].Value,
                        call_sid = callResultJson["call_sid"].Value,
                        message = callResultJson["message"].Value,
                        reason = callResultJson["reason"].Value
                    };

                    var response = new BookingExecuteResponse
                    {
                        booking_id = responseJson["booking_id"].Value,
                        status = responseJson["status"].Value,
                        restaurant = responseJson["restaurant"].Value,
                        confirmation = responseJson["confirmation"].Value,
                        date = responseJson["date"].Value,
                        time = responseJson["time"].Value,
                        message = !string.IsNullOrEmpty(responseJson["message"].Value)
                            ? responseJson["message"].Value
                            : responseJson["error"].Value,
                        fallback = responseJson["fallback"].Value,
                        restaurant_phone = responseJson["restaurant_phone"].Value,
                        call_result = callResult
                    };
                    Debug.Log(
                        $"[Booking] Response: {response.status} | " +
                        $"CallStatus: {response.call_result?.status} | " +
                        $"CallSid: {response.call_result?.call_sid}"
                    );
                    callback?.Invoke(response);
                }
                else
                {
                    Debug.LogError($"Booking execution failed: {request.error}");
                    callback?.Invoke(null);
                }
            }
        }
        
        /// <summary>
        /// Finalize booking and send confirmation
        /// </summary>
        public IEnumerator ConfirmBooking(System.Action<BookingConfirmResponse> callback = null)
        {
            string url = $"{backendUrl}/booking/confirm";
            var payload = new SessionPayload { session_id = _sessionId };
            string jsonPayload = JsonUtility.ToJson(payload);


            using (var request = new UnityWebRequest(url, "POST"))
            {
                var bodyRaw = Encoding.UTF8.GetBytes(jsonPayload);
                request.uploadHandler = new UploadHandlerRaw(bodyRaw);
                request.downloadHandler = new DownloadHandlerBuffer();
                request.SetRequestHeader("Content-Type", "application/json");
                
                yield return request.SendWebRequest();
                
                if (request.result == UnityWebRequest.Result.Success)
                {
                    var responseJson = JSON.Parse(request.downloadHandler.text);
                    var response = new BookingConfirmResponse
                    {
                        booking_id = responseJson["booking_id"].Value,
                        status = responseJson["status"].Value,
                        confirmation_email_sent = responseJson["confirmation_email_sent"].AsBool,
                        user_email = responseJson["user_email"].Value,
                        user_name = responseJson["user_name"].Value,
                        user_phone = responseJson["user_phone"].Value
                    };
                    callback?.Invoke(response);
                }
                else
                {
                    Debug.LogError($"Booking confirmation failed: {request.error}");
                    callback?.Invoke(null);
                }
            }
        }

        /// <summary>
        /// Get booking status updates from backend.
        /// Used to keep headset UI in sync during phone fallback.
        /// </summary>
        public IEnumerator GetBookingStatus(string bookingId, System.Action<BookingStatusResponse> callback = null)
        {
            string url = $"{backendUrl}/booking/{bookingId}/status?session_id={_sessionId}";

            using (var request = UnityWebRequest.Get(url))
            {
                request.downloadHandler = new DownloadHandlerBuffer();
                yield return request.SendWebRequest();

                if (request.result == UnityWebRequest.Result.Success)
                {
                    var responseJson = JSON.Parse(request.downloadHandler.text);
                    var confirmationJson = responseJson["confirmation"];

                    var response = new BookingStatusResponse
                    {
                        booking_id = responseJson["booking_id"].Value,
                        status = responseJson["status"].Value,
                        confirmation_number = confirmationJson["confirmation_number"].Value,
                        confirmation_method = confirmationJson["method"].Value
                    };

                    if (string.IsNullOrEmpty(response.confirmation_number))
                    {
                        response.confirmation_number = confirmationJson.Value;
                    }

                    callback?.Invoke(response);
                }
                else
                {
                    Debug.LogError($"Booking status fetch failed: {request.error}");
                    callback?.Invoke(null);
                }
            }
        }
    }
    
    // Request/Response Data Classes
    [System.Serializable]
    public class ImageUploadPayload
    {
        public string session_id;
        public string image_data;
        public string timestamp;
        public object metadata;
    }
    
    [System.Serializable]
    public class ImageUploadResponse
    {
        public string image_id;
        public string image_url;
        public string status;
        public string restaurant_extracted;
    }
    
    [System.Serializable]
    public class VoiceInputPayload
    {
        public string session_id;
        public string audio_data;
        public int attempt;
    }
    
    [System.Serializable]
    public class VoiceResponse
    {
        public string greeting_text;
        public string audio;
    }
    
    [System.Serializable]
    public class VoiceProcessResponse
    {
        public string transcription;
        public bool slots_complete;
        public string response_text;
        public string response_audio;
        // Extracted booking details (from voice processing)
        public string restaurant_name;
        public string date;
        public string time;
        public int party_size;
    }
    
    [System.Serializable]
    public class ConfirmationResponse
    {
        public string transcription;
        public bool confirmed;
        public string response_text;
        public string response_audio;
    }
    
    [System.Serializable]
    public class BookingExecutePayload
    {
        public string session_id;
        public string restaurant_name;
        public string date;
        public string time;
        public int party_size;
    }
    
    [System.Serializable]
    public class BookingExecuteResponse
    {
        public string booking_id;
        public string status;
        public string restaurant;
        public string confirmation;
        public string date;
        public string time;
        public string message;
        public string fallback;
        public string restaurant_phone;
        public PhoneCallResult call_result;
    }

    [System.Serializable]
    public class PhoneCallResult
    {
        public string status;
        public string call_sid;
        public string message;
        public string reason;
    }
    
    [System.Serializable]
    public class BookingConfirmResponse
    {
        public string booking_id;
        public string status;
        public bool confirmation_email_sent;
        public string user_email;
        public string user_name;
        public string user_phone;
    }

    [System.Serializable]
    public class BookingStatusResponse
    {
        public string booking_id;
        public string status;
        public string confirmation_number;
        public string confirmation_method;
    }

    [System.Serializable]
    public class SessionPayload {
        public string session_id;
    }

}
