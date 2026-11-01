"""High-fidelity LiveKit call audio recorder.

Subscribes to user and agent audio tracks using LiveKit RTC AudioMixer,
merges the streams in real-time, and persists standard 24kHz 16-bit PCM WAV
recordings without blocking the real-time speech pipeline.
"""

from __future__ import annotations

import asyncio
import logging
import wave
from pathlib import Path
from typing import Optional

from livekit import rtc

logger = logging.getLogger("voice_audio_recorder")


class CallAudioRecorder:
    """Asynchronous, multi-track audio recorder for LiveKit call sessions."""

    def __init__(
        self,
        session_id: str,
        output_dir: Optional[Path | str] = None,
        sample_rate: int = 24000,
        num_channels: int = 1,
    ) -> None:
        self.session_id = session_id
        self.sample_rate = sample_rate
        self.num_channels = num_channels

        base_dir = Path(__file__).resolve().parent
        self.output_dir = Path(output_dir) if output_dir else (base_dir / "recordings")
        self.output_dir.mkdir(parents=True, exist_ok=True)

        self.output_path = self.output_dir / f"{self.session_id}.wav"
        self.mixer = rtc.AudioMixer(sample_rate=self.sample_rate, num_channels=self.num_channels)

        self._active_streams: list[rtc.AudioStream] = []
        self._added_track_ids: set[str] = set()
        self._record_task: Optional[asyncio.Task] = None
        self._is_recording = False
        self._is_stopped = False

    def add_track(self, track: rtc.Track) -> bool:
        """Subscribe an audio track (remote participant or local agent) to the mixer."""
        if self._is_stopped or not track:
            return False

        track_id = getattr(track, "sid", None) or f"track_{id(track)}"
        if track_id in self._added_track_ids:
            return False
        self._added_track_ids.add(track_id)

        try:
            stream = rtc.AudioStream.from_track(
                track=track,
                sample_rate=self.sample_rate,
                num_channels=self.num_channels,
            )

            async def _frame_stream(s: rtc.AudioStream):
                try:
                    async for ev in s:
                        if ev and ev.frame:
                            yield ev.frame
                except asyncio.CancelledError:
                    pass
                except Exception as e:
                    logger.debug("AudioStream exception for track %s: %s", track_id, e)

            self.mixer.add_stream(_frame_stream(stream))
            self._active_streams.append(stream)
            logger.info("🎙️ [Audio Recorder] Successfully attached track %s to session %s recording", track_id, self.session_id)
            return True
        except Exception:
            logger.exception("Failed to add track %s to audio mixer for session %s", track_id, self.session_id)
            return False

    def start(self) -> None:
        """Start the background consumer loop to write mixed audio frames to WAV."""
        if self._is_recording or self._is_stopped:
            return
        self._is_recording = True
        self._record_task = asyncio.create_task(self._record_loop())
        logger.info("🎙️ [Audio Recorder] Recording started for session %s -> %s", self.session_id, self.output_path)

    async def _record_loop(self) -> None:
        """Background asynchronous writer loop."""
        try:
            with wave.open(str(self.output_path), "wb") as wav_file:
                wav_file.setnchannels(self.num_channels)
                wav_file.setsampwidth(2)  # 16-bit PCM = 2 bytes per sample
                wav_file.setframerate(self.sample_rate)

                async for frame in self.mixer:
                    if frame and frame.data:
                        pcm_bytes = bytes(frame.data)
                        wav_file.writeframes(pcm_bytes)
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("Error during audio recording loop for session %s", self.session_id)

    async def stop(self) -> str | None:
        """Cleanly close the mixer, streams, and finalize the WAV recording file."""
        if self._is_stopped:
            return str(self.output_path) if self.output_path.exists() else None

        self._is_stopped = True
        logger.info("🎙️ [Audio Recorder] Finalizing recording for session %s", self.session_id)

        try:
            # End mixer input and close
            try:
                self.mixer.end_input()
            except Exception:
                pass

            # Close individual streams
            for stream in self._active_streams:
                try:
                    await stream.aclose()
                except Exception:
                    pass
            self._active_streams.clear()

            # Close mixer
            try:
                await self.mixer.aclose()
            except Exception:
                pass

            # Cancel and await writer task
            if self._record_task and not self._record_task.done():
                self._record_task.cancel()
                try:
                    await self._record_task
                except asyncio.CancelledError:
                    pass

            if self.output_path.exists() and self.output_path.stat().st_size > 44:
                file_size_kb = self.output_path.stat().st_size / 1024
                logger.info("🎙️ [Audio Recorder] Successfully finalized %s (%.1f KB)", self.output_path.name, file_size_kb)
                return str(self.output_path)
            else:
                logger.warning("🎙️ [Audio Recorder] Recording file empty or missing for session %s", self.session_id)
                return None
        except Exception:
            logger.exception("Failed to cleanly stop audio recorder for session %s", self.session_id)
            return None
