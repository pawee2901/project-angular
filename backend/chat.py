import requests

url = "http://127.0.0.1:5000/ai-speaking"

while True:
    text = input("You: ")

    if text.lower() == "exit":
        break

    res = requests.post(url, json={
        "speech": text
    })

    print("AI:", res.json().get("reply"))