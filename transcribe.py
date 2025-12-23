import os
import sys
import tempfile
import torch
import whisper
from typing import Dict, List, Any, Optional, Callable

from utils import (
    ensure_output_dir,
    save_raw_json,
    save_words_json,
    save_cleaned_txt,
    save_cleaned_md,
    save_srt,
    save_vtt,
    extract_audio_with_ffmpeg,
    is_video_file,
)

# Speed optimization: Set PyTorch to use optimized backends
torch.set_num_threads(os.cpu_count() or 4)
if hasattr(torch, 'set_float32_matmul_precision'):
    torch.set_float32_matmul_precision('medium')


def get_device() -> str:
    """
    Detect the best available device for PyTorch.
    Returns: 'cuda' for NVIDIA GPU, 'mps' for Apple Silicon, 'cpu' as fallback
    """
    if torch.cuda.is_available():
        return 'cuda'
    elif hasattr(torch.backends, 'mps') and torch.backends.mps.is_available():
        return 'mps'
    else:
        return 'cpu'


def get_device_info() -> Dict[str, Any]:
    """Get detailed information about the compute device."""
    device = get_device()
    info = {
        'device': device,
        'device_name': 'CPU',
        'acceleration': False,
        'memory_gb': None
    }
    
    if device == 'cuda':
        info['device_name'] = torch.cuda.get_device_name(0)
        info['acceleration'] = True
        info['cuda_version'] = torch.version.cuda
        info['memory_gb'] = round(torch.cuda.get_device_properties(0).total_memory / (1024**3), 1)
    elif device == 'mps':
        info['device_name'] = 'Apple Silicon GPU (MPS)'
        info['acceleration'] = True
    
    return info

def get_model_path() -> str:
    """Get the path where Whisper models are stored."""
    if getattr(sys, 'frozen', False):
        return os.path.join(os.path.dirname(sys.executable), 'models')
    return os.path.join(os.path.expanduser('~'), '.cache', 'whisper')

def is_model_downloaded(model_name: str = "base") -> bool:
    """Check if a Whisper model is already downloaded."""
    model_path = get_model_path()
    model_file = os.path.join(model_path, f"{model_name}.pt")
    return os.path.exists(model_file)

def load_whisper_model(
    model_name: str = "base",
    progress_callback: Optional[Callable[[float, str], None]] = None
) -> whisper.Whisper:
    """Load Whisper model with optional progress callback for first-time download."""
    device = get_device()
    device_info = get_device_info()
    
    if progress_callback:
        if not is_model_downloaded(model_name):
            progress_callback(0.0, f"Downloading {model_name} model (first time only)...")
        else:
            progress_callback(0.0, f"Loading {model_name} model on {device_info['device_name']}...")
    
    download_root = get_model_path()
    os.makedirs(download_root, exist_ok=True)
    
    # Load model on the best available device
    model = whisper.load_model(model_name, device=device, download_root=download_root)
    
    # Speed optimization: Use half precision on GPU for faster inference
    if device == 'cuda':
        model = model.half()
    
    if progress_callback:
        accel_status = "GPU accelerated" if device_info['acceleration'] else "CPU mode"
        mem_info = f" ({device_info['memory_gb']}GB VRAM)" if device_info.get('memory_gb') else ""
        progress_callback(1.0, f"Model loaded on {device_info['device_name']}{mem_info} ({accel_status})")
    
    return model

def transcribe_audio(
    audio_path: str,
    model: whisper.Whisper,
    confidence_threshold: float = 0.80,
    low_confidence_threshold: float = 0.50,
    progress_callback: Optional[Callable[[float, str], None]] = None
) -> Dict[str, Any]:
    """
    Transcribe audio file using Whisper with word-level timestamps.
    
    Args:
        audio_path: Path to the audio/video file
        model: Loaded Whisper model
        confidence_threshold: Words below this confidence get [[UNKNOWN]] marker
        low_confidence_threshold: Words below this confidence get [[UNKNOWN*]] marker
        progress_callback: Optional callback for progress updates
        
    Returns:
        Dictionary containing paths to output files and transcript data
    """
    output_dir = ensure_output_dir()
    
    if progress_callback:
        progress_callback(0.1, "Preparing audio file...")
    
    temp_audio = None
    try:
        if is_video_file(audio_path):
            if progress_callback:
                progress_callback(0.15, "Extracting audio from video...")
            temp_audio = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
            temp_audio.close()
            audio_path = extract_audio_with_ffmpeg(audio_path, temp_audio.name)
        
        if progress_callback:
            progress_callback(0.2, "Transcribing with Whisper (this may take a while)...")
        
        # Speed optimization: Use fp16 on CUDA, beam_size=1 for faster decoding
        device = get_device()
        result = model.transcribe(
            audio_path,
            word_timestamps=True,
            verbose=False,
            fp16=(device == 'cuda'),
            beam_size=5,
            best_of=5,
            condition_on_previous_text=True,
        )
        
        if progress_callback:
            progress_callback(0.6, "Processing word-level data...")
        
        words_data = []
        segments = result.get('segments', [])
        
        for segment in segments:
            for word_info in segment.get('words', []):
                word_entry = {
                    'word': word_info.get('word', '').strip(),
                    'start': round(word_info.get('start', 0), 3),
                    'end': round(word_info.get('end', 0), 3),
                    'confidence': round(word_info.get('probability', 1.0), 4),
                    'speaker': None
                }
                words_data.append(word_entry)
        
        if progress_callback:
            progress_callback(0.7, "Applying confidence thresholds...")
        
        cleaned_words = []
        unknown_count = 0
        unknown_star_count = 0
        
        for word_entry in words_data:
            word = word_entry['word']
            confidence = word_entry['confidence']
            
            if confidence < low_confidence_threshold:
                cleaned_words.append('[[UNKNOWN*]]')
                unknown_star_count += 1
                unknown_count += 1
            elif confidence < confidence_threshold:
                cleaned_words.append('[[UNKNOWN]]')
                unknown_count += 1
            else:
                cleaned_words.append(word)
        
        cleaned_text = ' '.join(cleaned_words)
        cleaned_text = cleaned_text.replace(' ,', ',').replace(' .', '.').replace(' ?', '?').replace(' !', '!')
        cleaned_text = cleaned_text.replace('  ', ' ').strip()
        
        if progress_callback:
            progress_callback(0.85, "Saving output files...")
        
        raw_json_path = save_raw_json(result, output_dir)
        words_json_path = save_words_json(words_data, output_dir)
        cleaned_txt_path = save_cleaned_txt(cleaned_text, output_dir)
        cleaned_md_path = save_cleaned_md(
            cleaned_text,
            len(words_data),
            unknown_count,
            unknown_star_count,
            output_dir
        )
        
        if progress_callback:
            progress_callback(0.9, "Generating subtitle files...")
        
        srt_path = save_srt(segments, output_dir)
        vtt_path = save_vtt(segments, output_dir)
        
        if progress_callback:
            progress_callback(1.0, "Transcription complete!")
        
        return {
            'success': True,
            'cleaned_text': cleaned_text,
            'total_words': len(words_data),
            'unknown_count': unknown_count,
            'unknown_star_count': unknown_star_count,
            'files': {
                'raw_json': raw_json_path,
                'words_json': words_json_path,
                'cleaned_txt': cleaned_txt_path,
                'cleaned_md': cleaned_md_path,
                'srt': srt_path,
                'vtt': vtt_path
            }
        }
        
    except Exception as e:
        return {
            'success': False,
            'error': str(e),
            'cleaned_text': '',
            'total_words': 0,
            'unknown_count': 0,
            'unknown_star_count': 0,
            'files': {}
        }
    finally:
        if temp_audio and os.path.exists(temp_audio.name):
            os.unlink(temp_audio.name)


def get_model_info() -> Dict[str, str]:
    """Get information about available Whisper models."""
    return {
        'tiny': 'Fastest, lowest accuracy (~1GB VRAM)',
        'base': 'Good balance of speed and accuracy (~1GB VRAM)',
        'small': 'Better accuracy, slower (~2GB VRAM)',
        'medium': 'High accuracy, requires more resources (~5GB VRAM)',
        'large': 'Best accuracy, slowest, requires GPU (~10GB VRAM)'
    }
