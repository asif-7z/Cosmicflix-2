
import torch

print("PyTorch version:", torch.__version__)
print("CUDA runtime:", torch.version.cuda)
print("CUDA available:", torch.cuda.is_available())

if torch.cuda.is_available():
    print("GPU:", torch.cuda.get_device_name(0))
    print("GPU count:", torch.cuda.device_count())
    print("GPU capability:", torch.cuda.get_device_capability(0))
    print(
        "GPU memory:",
        round(torch.cuda.get_device_properties(0).total_memory / 1024**3, 2),
        "GB"
    )

    x = torch.rand(3, 3, device="cuda")
    print("GPU computation successful:")
    print(x @ x)

else:
    print("CUDA is not available. Check NVIDIA drivers.")
