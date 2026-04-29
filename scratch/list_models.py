from google import genai

client = genai.Client(api_key="AIzaSyCEB4KC67zj-a9mYS5UmnlJPCcB0o_JYZY")

for m in client.models.list():
    print(m)
