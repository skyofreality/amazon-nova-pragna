using UnityEngine;

public class UIFollowHead : MonoBehaviour {
    [SerializeField] private Transform head; // CenterEyeAnchor
    [SerializeField] private float distance = 1.2f;
    [SerializeField] private float heightOffset = -0.1f;
    [SerializeField] private bool followYawOnly = true;

    void LateUpdate() {
        if (!head) return;

        // Position in front
        Vector3 forward = head.forward;
        if (followYawOnly) {
            forward.y = 0f;
            forward.Normalize();
        }

        transform.position = head.position + forward * distance + Vector3.up * heightOffset;

        // Rotate to face the head
        Vector3 lookDir = head.position - transform.position; //  correct
        lookDir.y = 0f;
        if (lookDir.sqrMagnitude > 0.001f)
            transform.rotation = Quaternion.LookRotation(-lookDir);
    }
}
