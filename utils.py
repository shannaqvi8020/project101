import os
import json
from datetime import datetime
from typing import List, Dict, Any, Optional

OUTPUT_DIR = "output"

def ensure_output_dir() -> str:
    """Create output directory if it doesn't exist."""
    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR)
    return OUTPUT_DIR

def get_timestamp() -> str:
    """Get current timestamp for file naming."""
    return datetime.now().strftime("%Y%m%d_%H%M%S")

def save_raw_json(data: Any, output_dir: str, filename: str = "transcript.raw.json") -> str:
    """Save raw WhisperX output as JSON."""
    filepath = os.path.join(output_dir, filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False, default=str)
    return filepath

def save_words_json(words: List[Dict], output_dir: str, filename: str = "transcript.words.json") -> str:
    """Save normalized word data as JSON."""
    filepath = os.path.join(output_dir, filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        json.dump(words, f, indent=2, ensure_ascii=False)
    return filepath

def save_cleaned_txt(text: str, output_dir: str, filename: str = "transcript.cleaned.txt") -> str:
    """Save cleaned transcript as plain text."""
    filepath = os.path.join(output_dir, filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(text)
    return filepath

def save_cleaned_md(
    text: str,
    total_words: int,
    unknown_count: int,
    unknown_star_count: int,
    output_dir: str,
    filename: str = "transcript.cleaned.md"
) -> str:
    """Save cleaned transcript as markdown with stats header."""
    unknown_percentage = (unknown_count / total_words * 100) if total_words > 0 else 0
    unknown_star_percentage = (unknown_star_count / total_words * 100) if total_words > 0 else 0
    
    header = f"""# Transcription Review Index

| Metric | Value |
|--------|-------|
| Total Words | {total_words} |
| Unknown (confidence < 0.80) | {unknown_count} ({unknown_percentage:.1f}%) |
| Unknown* (confidence < 0.50) | {unknown_star_count} ({unknown_star_percentage:.1f}%) |

---

## Transcript

"""
    filepath = os.path.join(output_dir, filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write(header + text)
    return filepath

def format_timestamp_srt(seconds: float) -> str:
    """Format seconds to SRT timestamp format: HH:MM:SS,mmm"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds % 1) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d},{millis:03d}"

def format_timestamp_vtt(seconds: float) -> str:
    """Format seconds to VTT timestamp format: HH:MM:SS.mmm"""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    millis = int((seconds % 1) * 1000)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}.{millis:03d}"

def save_srt(segments: List[Dict], output_dir: str, filename: str = "transcript.srt") -> str:
    """Save transcript as SRT subtitle file."""
    filepath = os.path.join(output_dir, filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        for i, segment in enumerate(segments, 1):
            start = format_timestamp_srt(segment.get('start', 0))
            end = format_timestamp_srt(segment.get('end', 0))
            text = segment.get('text', '').strip()
            f.write(f"{i}\n{start} --> {end}\n{text}\n\n")
    return filepath

def save_vtt(segments: List[Dict], output_dir: str, filename: str = "transcript.vtt") -> str:
    """Save transcript as VTT subtitle file."""
    filepath = os.path.join(output_dir, filename)
    with open(filepath, 'w', encoding='utf-8') as f:
        f.write("WEBVTT\n\n")
        for i, segment in enumerate(segments, 1):
            start = format_timestamp_vtt(segment.get('start', 0))
            end = format_timestamp_vtt(segment.get('end', 0))
            text = segment.get('text', '').strip()
            f.write(f"{i}\n{start} --> {end}\n{text}\n\n")
    return filepath

def extract_audio_with_ffmpeg(input_path: str, output_path: str) -> str:
    """Extract audio from video file using ffmpeg."""
    import ffmpeg
    try:
        (
            ffmpeg
            .input(input_path)
            .output(output_path, acodec='pcm_s16le', ar='16000', ac=1)
            .overwrite_output()
            .run(capture_stdout=True, capture_stderr=True)
        )
        return output_path
    except ffmpeg.Error as e:
        raise RuntimeError(f"FFmpeg error: {e.stderr.decode() if e.stderr else str(e)}")

def is_video_file(filepath: str) -> bool:
    """Check if the file is a video format."""
    video_extensions = {'.mp4', '.mov', '.avi', '.mkv', '.webm', '.flv'}
    _, ext = os.path.splitext(filepath.lower())
    return ext in video_extensions

def get_supported_extensions() -> List[str]:
    """Get list of supported file extensions."""
    return ['.mp3', '.wav', '.m4a', '.aac', '.mp4', '.mov', '.flac', '.ogg', '.wma']
