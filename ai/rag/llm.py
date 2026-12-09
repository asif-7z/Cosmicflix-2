import time
import torch
from transformers import (
    AutoTokenizer,
    AutoModelForCausalLM,
    BitsAndBytesConfig,
)

MODEL_ID = "google/gemma-2-2b-it"

# Keep model objects cached so they are loaded only once.
_tokenizer = None
_model = None


def load_llm():
    global _tokenizer, _model

    if _model is not None and _tokenizer is not None:
        return _tokenizer, _model

    print("CUDA available:", torch.cuda.is_available())

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is not available!")

    print("GPU:", torch.cuda.get_device_name(0))
    print(
        "Free VRAM:",
        round(torch.cuda.mem_get_info(0)[0] / 1024**3, 2),
        "GB",
    )

    quantization_config = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_compute_dtype=torch.float16,
        bnb_4bit_use_double_quant=True,
    )

    print("\nLoading tokenizer...")
    _tokenizer = AutoTokenizer.from_pretrained(MODEL_ID)

    print("\nLoading Gemma 2 2B IT...")
    _model = AutoModelForCausalLM.from_pretrained(
        MODEL_ID,
        quantization_config=quantization_config,
        dtype=torch.float16,
        device_map="auto",
        max_memory={0: "3GiB", "cpu": "10GiB"},
        low_cpu_mem_usage=True,
       
    )

    _model.eval()

    print(
        "Model device map:",
        getattr(_model, "hf_device_map", "Not available")
    )

    print("Model type:", type(_model))
    print("First parameter device:", next(_model.parameters()).device)

    print(
        "GPU allocated:",
        round(torch.cuda.memory_allocated(0) / 1024**3, 2),
        "GB"
    )
    print("\nGemma loaded successfully!")
    print("Model device map:",getattr(_model, "hf_device_map", "Not available")
)

    return _tokenizer, _model



def generate_text(prompt, max_new_tokens=200):
    total_start = time.perf_counter()

    load_start = time.perf_counter()
    tokenizer, model = load_llm()
    load_time = time.perf_counter() - load_start

    messages = [{"role": "user", "content": prompt}]

    tokenize_start = time.perf_counter()

    formatted_prompt = tokenizer.apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True
    )

    inputs = tokenizer(
        formatted_prompt,
        return_tensors="pt"
    )

    input_device = model.get_input_embeddings().weight.device
    inputs = inputs.to(input_device)

    tokenize_time = time.perf_counter() - tokenize_start


    generation_start = time.perf_counter()

    with torch.inference_mode():
        outputs = model.generate(
            **inputs,
            max_new_tokens=max_new_tokens,
            do_sample=False,
            use_cache=True,
            pad_token_id=tokenizer.eos_token_id,
        )

    if torch.cuda.is_available():
        torch.cuda.synchronize()

    generation_time = time.perf_counter() - generation_start


    input_tokens = inputs["input_ids"].shape[1]
    output_tokens = outputs.shape[1] - input_tokens

    response = tokenizer.decode(
        outputs[0][input_tokens:],
        skip_special_tokens=True,
    )

    total_time = time.perf_counter() - total_start

    print("\n========== COSMO PERFORMANCE ==========")
    print(f"Model load time:       {load_time:.3f} sec")
    print(f"Tokenization time:     {tokenize_time:.3f} sec")
    print(f"Generation time:       {generation_time:.3f} sec")
    print(f"Input tokens:          {input_tokens}")
    print(f"Generated tokens:      {output_tokens}")
    print(f"Total LLM time:        {total_time:.3f} sec")
    print("=======================================\n")

    return response.strip()
