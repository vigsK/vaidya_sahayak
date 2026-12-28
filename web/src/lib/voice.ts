// Joining a LiveKit voice room with the microphone on, for the patient's call and the doctor's.
import type { Room } from "livekit-client";

/** The room was joined, but nobody in it would hear this person. */
export class MicNotPublished extends Error {
  constructor() {
    super("microphone not published");
  }
}

export function isMicBlocked(err: unknown): boolean {
  return err instanceof DOMException && (err.name === "NotAllowedError" || err.name === "SecurityError");
}

/**
 * Ask for the microphone, connect, start audio and publish the microphone. Returns only once the
 * microphone track is confirmed published; otherwise leaves the room and throws.
 */
export async function connectVoice(url: string, token: string, on: {
  /** A track to play. `attach` makes its element, which starts playing even if it is never put on the page. */
  audio: (attach: () => HTMLMediaElement) => void;
  soundBlocked: (blocked: boolean) => void;
  /** Called as soon as the room is connected, before the microphone is published. */
  connected?: (room: Room) => void;
  disconnected?: (room: Room) => void;
}): Promise<Room> {
  // Mic before room: the agent starts speaking the moment someone joins, so asking for the
  // microphone afterwards would have it greet while the permission prompt is still open.
  const probe = await navigator.mediaDevices.getUserMedia({ audio: true });
  probe.getTracks().forEach((t) => t.stop());
  const { Room, RoomEvent, Track } = await import("livekit-client");
  const room = new Room();
  room.on(RoomEvent.TrackSubscribed, (track) => {
    if (track.kind === "audio") on.audio(() => track.attach());
  });
  room.on(RoomEvent.AudioPlaybackStatusChanged, () => on.soundBlocked(!room.canPlaybackAudio));
  room.on(RoomEvent.Disconnected, () => on.disconnected?.(room));
  try {
    await room.connect(url, token);
    on.connected?.(room);
    try {
      await room.startAudio();
    } catch {
      on.soundBlocked(true);
    }
    await room.localParticipant.setMicrophoneEnabled(true);
    if (!room.localParticipant.getTrackPublication(Track.Source.Microphone)?.track) {
      throw new MicNotPublished();
    }
    return room;
  } catch (err) {
    void room.disconnect();
    throw err;
  }
}
