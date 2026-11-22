"""Talking to the local model through Ollama."""
import ollama
from config import MODEL

def ask_gemma(prompt):
    response = ollama.chat(
        model=MODEL,
        messages=[
            {
                "role": "user",
                "content": prompt
            }
        ],
        options={
            "temperature": 0
        }
    )
    return response["message"]["content"].strip()