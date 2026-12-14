from pathlib import Path
import subprocess, sys

Path("/content/datasets").mkdir(parents=True, exist_ok=True)
subprocess.check_call([
    sys.executable, "-m", "pip", "install", "-q",
    "transformers>=4.46.0", "accelerate>=0.34.0", "bitsandbytes>=0.44.0", "huggingface_hub>=0.25.0"
])
import torch
print(f"PREP_OK CUDA={torch.cuda.is_available()} GPU={torch.cuda.get_device_name(0) if torch.cuda.is_available() else 'None'}")
