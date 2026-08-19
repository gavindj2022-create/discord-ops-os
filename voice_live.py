from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class AudioJob:
    user_id: str
    pcm: bytes
    sample_rate: int


class EdgeTTS:
    def synthesize(self, text, voice):
        return str(text)


class VoiceRuntime:
    def __init__(self, *, tts=None, voice_name="en-GB-RyanNeural", owner_id=None, audio_filter=None):
        self.tts = tts or EdgeTTS()
        self.voice_name = voice_name
        self.owner_id = str(owner_id) if owner_id is not None else None
        self.audio_filter = audio_filter
        self.voice_client = None
        self.audio_jobs = deque()
        self.listening = False
        self.killed = False
        self.stop_reason = ""

    def attach(self, voice_client):
        self.voice_client = voice_client

    def start_listening(self, sink=None):
        if not self.voice_client:
            raise RuntimeError("voice client is not attached")
        self.killed = False
        self.stop_reason = ""
        self.voice_client.listen(sink or self)
        self.listening = True

    def stop_listening(self):
        if self.voice_client and hasattr(self.voice_client, "stop_listening"):
            self.voice_client.stop_listening()
        self.listening = False

    def enqueue_audio(self, *, user_id, pcm, sample_rate):
        if self.killed:
            return False
        if self.owner_id is not None and str(user_id) != self.owner_id:
            return False
        if self.audio_filter and not self.audio_filter(user_id=user_id, pcm=pcm, sample_rate=sample_rate):
            return False
        self.audio_jobs.append(AudioJob(str(user_id), bytes(pcm), int(sample_rate)))
        return True

    def next_audio_job(self):
        if self.killed:
            return None
        if not self.audio_jobs:
            return None
        return self.audio_jobs.popleft()

    def speak_reply(self, text):
        if not self.voice_client:
            raise RuntimeError("voice client is not attached")
        if self.killed:
            raise RuntimeError("voice runtime is stopped")
        audio_source = self.tts.synthesize(text, self.voice_name)
        self.voice_client.play(audio_source)
        return audio_source

    def kill(self, reason):
        self.killed = True
        self.stop_reason = str(reason or "stopped")
        self.stop_listening()
        self.audio_jobs.clear()
