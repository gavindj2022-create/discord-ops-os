import pytest

from voice_live import AudioJob, EdgeTTS, VoiceRuntime


class FakeVoiceClient:
    def __init__(self):
        self.listen_calls = []
        self.stop_calls = 0
        self.played = []

    def listen(self, sink):
        self.listen_calls.append(sink)

    def stop_listening(self):
        self.stop_calls += 1

    def play(self, source):
        self.played.append(source)


class FakeTTS:
    def __init__(self):
        self.calls = []

    def synthesize(self, text, voice):
        self.calls.append((text, voice))
        return f"audio:{voice}:{text}"


def test_audio_job_is_frozen_and_coerces_runtime_inputs():
    job = AudioJob(user_id="gav", pcm=b"abc", sample_rate=48000)

    assert job.user_id == "gav"
    assert job.pcm == b"abc"
    assert job.sample_rate == 48000

    with pytest.raises(Exception):
        job.user_id = "other"


def test_edge_tts_placeholder_returns_string_text_without_network():
    assert EdgeTTS().synthesize(123, "voice") == "123"


def test_runtime_attaches_and_starts_listening_with_default_or_custom_sink():
    runtime = VoiceRuntime(tts=FakeTTS())
    client = FakeVoiceClient()
    sink = object()

    with pytest.raises(RuntimeError):
        runtime.start_listening()

    runtime.attach(client)
    runtime.start_listening()
    runtime.stop_listening()
    runtime.start_listening(sink=sink)

    assert client.listen_calls == [runtime, sink]
    assert client.stop_calls == 1
    assert runtime.listening is True


def test_stop_listening_without_stop_method_still_clears_runtime_flag():
    runtime = VoiceRuntime(tts=FakeTTS())
    client = object()

    runtime.attach(client)
    runtime.listening = True
    runtime.stop_listening()

    assert runtime.listening is False


def test_audio_callback_enqueues_coerced_jobs_and_fifo_pops():
    runtime = VoiceRuntime(tts=FakeTTS())

    assert runtime.enqueue_audio(user_id=123, pcm=bytearray(b"abc"), sample_rate="48000") is True
    assert runtime.enqueue_audio(user_id="gav", pcm=b"def", sample_rate=16000) is True

    first = runtime.next_audio_job()
    second = runtime.next_audio_job()

    assert first == AudioJob(user_id="123", pcm=b"abc", sample_rate=48000)
    assert second == AudioJob(user_id="gav", pcm=b"def", sample_rate=16000)
    assert runtime.next_audio_job() is None


def test_audio_callback_filters_non_owner_and_filter_rejections():
    runtime = VoiceRuntime(
        tts=FakeTTS(),
        owner_id="gav",
        audio_filter=lambda **metadata: metadata["sample_rate"] == 48000,
    )

    assert runtime.enqueue_audio(user_id="other", pcm=b"abc", sample_rate=48000) is False
    assert runtime.enqueue_audio(user_id="gav", pcm=b"abc", sample_rate=16000) is False
    assert runtime.enqueue_audio(user_id="gav", pcm=b"abc", sample_rate=48000) is True

    assert runtime.next_audio_job() == AudioJob("gav", b"abc", 48000)
    assert runtime.next_audio_job() is None


def test_speak_reply_uses_tts_voice_name_and_voice_client_play():
    tts = FakeTTS()
    runtime = VoiceRuntime(tts=tts, voice_name="en-GB-RyanNeural")
    client = FakeVoiceClient()

    with pytest.raises(RuntimeError):
        runtime.speak_reply("Hello")

    runtime.attach(client)
    source = runtime.speak_reply("Hello")

    assert source == "audio:en-GB-RyanNeural:Hello"
    assert tts.calls == [("Hello", "en-GB-RyanNeural")]
    assert client.played == [source]


def test_kill_records_normalized_reason_stops_listening_and_clears_audio_queue():
    runtime = VoiceRuntime(tts=FakeTTS())
    client = FakeVoiceClient()
    runtime.attach(client)
    runtime.start_listening()
    runtime.enqueue_audio(user_id="gav", pcm=b"abc", sample_rate=48000)

    runtime.kill("")

    assert runtime.stop_reason == "stopped"
    assert runtime.killed is True
    assert runtime.listening is False
    assert client.stop_calls == 1
    assert runtime.next_audio_job() is None


def test_kill_blocks_late_audio_and_playback_until_restart():
    runtime = VoiceRuntime(tts=FakeTTS(), owner_id="gav")
    client = FakeVoiceClient()
    runtime.attach(client)
    runtime.start_listening()

    runtime.kill("stop")

    assert runtime.enqueue_audio(user_id="gav", pcm=b"late", sample_rate=48000) is False
    assert runtime.next_audio_job() is None
    with pytest.raises(RuntimeError):
        runtime.speak_reply("late reply")

    runtime.start_listening()

    assert runtime.killed is False
    assert runtime.stop_reason == ""
    assert runtime.enqueue_audio(user_id="gav", pcm=b"new", sample_rate=48000) is True
