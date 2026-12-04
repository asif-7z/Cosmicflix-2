
import torch
from transformers import (
    AutoTokenizer,
    AutoModelForCausalLM,
    BitsAndBytesConfig,
)

MODEL_ID = "google/gemma-2-2b-it"

print("CUDA available:", torch.cuda.is_available())

if not torch.cuda.is_available():
    raise RuntimeError("CUDA GPU is not available!")

print("GPU:", torch.cuda.get_device_name(0))
print("Free VRAM:",
      round(torch.cuda.mem_get_info(0)[0] / 1024**3, 2), "GB")

# Configure 4-bit NF4 quantization
quantization_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_compute_dtype=torch.float16,
    bnb_4bit_use_double_quant=True,
)

print("\nLoading tokenizer...")

tokenizer = AutoTokenizer.from_pretrained(
    MODEL_ID
)

print("\nLoading Gemma 2 2B IT...")

model = AutoModelForCausalLM.from_pretrained(
    MODEL_ID,
    quantization_config=quantization_config,
    dtype=torch.float16,
    device_map="auto",
    max_memory={0: "3GiB", "cpu": "10GiB"},
    low_cpu_mem_usage=True,
)

model.eval()

print("\nModel loaded successfully!")
print("Device map:", getattr(model, "hf_device_map", "Not exposed"))

# First conversation
messages = [
    {
        "role": "user",
        "content": "You are the AI assistant for CosmicFlix. "
                   "Introduce yourself in two sentences."
    }
]

prompt = tokenizer.apply_chat_template(
    messages,
    tokenize=False,
    add_generation_prompt=True,
)

inputs = tokenizer(
    prompt,
    return_tensors="pt"
)

input_device = model.get_input_embeddings().weight.device
inputs = inputs.to(input_device)

print("\nGenerating response...")

with torch.inference_mode():
    outputs = model.generate(
        **inputs,
        max_new_tokens=100,
        do_sample=True,
        temperature=0.7,
        top_p=0.9,
        pad_token_id=tokenizer.eos_token_id,
    )

response = tokenizer.decode(
    outputs[0][inputs["input_ids"].shape[1]:],
    skip_special_tokens=True,
)

print("\n========== GEMMA RESPONSE ==========")
print(response)
print("====================================")

print("\nGPU memory allocated:",
      round(torch.cuda.memory_allocated(0) / 1024**3, 2), "GB")
