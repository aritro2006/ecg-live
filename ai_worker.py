import firebase_admin
from firebase_admin import credentials
from firebase_admin import db
import time
from google import genai
from google.genai import types

# --- 1. YOUR CREDENTIALS ---
# Firebase
cred = credentials.Certificate("firebase_key.json")
firebase_admin.initialize_app(cred, {
    'databaseURL': 'https://idp-ecg-default-rtdb.firebaseio.com/'
})

# Generative AI (Get a free key from Google AI Studio)
AI_API_KEY = "YOUR_GEMINI_API_KEY"
client = genai.Client(api_key=AI_API_KEY)

# Cooldown timer to prevent spamming the AI API and hitting rate limits
last_ai_call_time = 0
COOLDOWN_SECONDS = 10 

def extract_vitals(data_node):
    """
    Recursively hunts through the Firebase payload to find the vitals,
    ignoring whatever random packet name the ESP32 assigned it.
    """
    if isinstance(data_node, dict):
        # Did we find the arrays?
        if 'bpm_avg' in data_node and 'spo2' in data_node:
            return data_node
        
        # If not, keep digging deeper into the dictionary
        for key, value in data_node.items():
            result = extract_vitals(value)
            if result:
                return result
    return None

def process_stream(event):
    global last_ai_call_time
    
    # We only care about new data being added (put)
    if event.event_type == 'put' and event.data:
        
        # Hunt for the vitals in the messy payload
        vitals = extract_vitals(event.data)
        
        if vitals:
            bpm_array = vitals.get('bpm_avg', [])
            spo2_array = vitals.get('spo2', [])
            
            if not bpm_array or not spo2_array:
                return
                
            current_bpm = bpm_array[-1]
            current_spo2 = spo2_array[-1]
            
            print(f"\n[+] Data Found! BPM: {current_bpm}, SpO2: {current_spo2}%")
            
            # Check if we are allowed to call the AI yet
            if time.time() - last_ai_call_time > COOLDOWN_SECONDS:
                last_ai_call_time = time.time()
                run_ai_diagnosis(current_bpm, current_spo2)
            else:
                print("[-] AI on cooldown. Waiting...")

def run_ai_diagnosis(bpm, spo2):
    print("[*] Asking AI for analysis...")
    
    prompt = f"""
    You are a clinical monitoring AI. 
    A patient currently has a Heart Rate of {bpm} BPM and a Blood Oxygen level (SpO2) of {spo2}%.
    Write a very brief, 1-to-2 sentence medical analysis of these vitals. 
    Keep it professional, direct, and suitable for a dashboard display.
    """
    
    try:
        # Call the Gemini model
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.2, # Keep it strictly factual, low creativity
            )
        )
        
        ai_suggestion = response.text.strip()
        print(f"[>] AI Suggestion: {ai_suggestion}")
        
        # Write the AI's thought back to your GitHub Dashboard!
        db.reference('/ai_analysis').set({
            'suggestion': ai_suggestion,
            'timestamp': time.time()
        })
        
    except Exception as e:
        print(f"[!] AI API Error: {e}")

# --- Start the Script ---
print("🚀 AI Worker Booting Up...")
print("Listening to the ENTIRE database to catch stray ESP32 packets...")

# Listen to the root of the database so we catch everything
db.reference('/').listen(process_stream)

try:
    while True:
        time.sleep(1)
except KeyboardInterrupt:
    print("\nShutting down.")
