"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { Room } from "livekit-client";
import { connectVoice, isMicBlocked, MicNotPublished } from "@/lib/voice";

export type VoiceStatus = "idle" | "joining" | "live" | "error";

function audioHost(): HTMLElement {
  let host = document.getElementById("vaidya-sahayak-audio-host");
  if (!host) {
    host = document.createElement("div");
    host.id = "vaidya-sahayak-audio-host";
    host.hidden = true;
    document.body.appendChild(host);
  }
  return host;
}

/**
 * One LiveKit room at a time with the microphone on. Used by the doctor, who is first in a private
 * briefing room and then in the patient's room.
 *
 * "Connected" is only reported once the microphone track is confirmed published. Staying joined as a
 * listener whose mic silently failed (blocked permission, no device) looks like a working call to the
 * person but nobody can hear them -- so that case is an error with a message and a retry, never a join.
 */
export function useVoiceRoom() {
  const room = useRef<Room | null>(null);
  const busy = useRef(false);
  const [status, setStatus] = useState<VoiceStatus>("idle");
  const [error, setError] = useState<string | null>(null);
  const [kind, setKind] = useState<string | null>(null);
  const [needsSoundTap, setNeedsSoundTap] = useState(false);

  const leave = useCallback(() => {
    room.current?.disconnect();
    room.current = null;
    audioHost().replaceChildren();
    setStatus("idle");
    setKind(null);
    setNeedsSoundTap(false);
  }, []);

  const join = useCallback(async (nextKind: string, url: string, token: string) => {
    if (busy.current) return;
    busy.current = true;
    room.current?.disconnect(); // e.g. leaving the briefing room for the patient's
    room.current = null;
    audioHost().replaceChildren();
    setStatus("joining");
    setError(null);
    try {
      const r = await connectVoice(url, token, {
        audio: (attach) => audioHost().appendChild(attach()),
        soundBlocked: setNeedsSoundTap,
      });
      room.current = r;
      setKind(nextKind);
      setStatus("live");
    } catch (err) {
      console.error("voice join failed", err);
      const why = err instanceof MicNotPublished ? "the microphone was not published to the call"
        : err instanceof Error ? err.message : String(err);
      setError(isMicBlocked(err) ? "The microphone is blocked. Allow it for this site in the browser, then try again."
        : `Could not start voice (${why}).`);
      setStatus("error");
    } finally {
      busy.current = false;
    }
  }, []);

  const enableSound = useCallback(() => {
    void room.current?.startAudio().then(() => setNeedsSoundTap(false)).catch(() => {});
  }, []);

  useEffect(() => () => { room.current?.disconnect(); }, []);

  return { status, error, kind, needsSoundTap, join, leave, enableSound };
}
