// P4-003 live webcam selfie. The stream never leaves the browser: only the still the
// participant chooses to use is shrunk and sent, exactly like an uploaded file.

export interface CameraNavigator {
  mediaDevices?: { getUserMedia?: unknown };
}

/** The camera button is offered only where getUserMedia exists on a secure page. */
export function cameraAvailable(nav: CameraNavigator | undefined, secureContext: boolean): boolean {
  return secureContext && typeof nav?.mediaDevices?.getUserMedia === "function";
}

/** Front camera, video only; no audio is ever requested. */
export const CAMERA_CONSTRAINTS = {
  audio: false,
  video: { facingMode: "user", width: { ideal: 1280 }, height: { ideal: 960 } },
} as const;

/** Fixed participant-facing text for a camera error; the browser's message is never shown. */
export function cameraFailureText(error: unknown): string {
  const name = error && typeof error === "object" && "name" in error ? String(error.name) : "";
  switch (name) {
    case "NotAllowedError":
    case "SecurityError":
      return "Camera access was not allowed. Allow the camera in your browser, or choose a photo instead.";
    case "NotFoundError":
    case "OverconstrainedError":
      return "No camera was found. Choose a photo instead.";
    case "NotReadableError":
      return "The camera is in use by another app. Close it and try again, or choose a photo instead.";
    default:
      return "The camera could not be started. Choose a photo instead.";
  }
}

interface StoppableStream {
  getTracks(): { stop(): void }[];
}

/** Turns the camera off (the browser's camera light goes out). Safe to call twice. */
export function stopStream(stream: StoppableStream | null | undefined): void {
  for (const track of stream?.getTracks() ?? []) track.stop();
}
