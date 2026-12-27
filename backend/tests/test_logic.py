import sys
from datetime import datetime
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.logic import detect_language, extract_reattempt, extract_address, is_confirmation, is_stop, valid_reattempt

def test_detect_supported_languages():
    assert detect_language("Namaste, kal subah") == "hinglish"
    assert detect_language("कल सुबह ठीक है") == "hi"
    assert detect_language("நாளை காலை") == "ta"
    assert detect_language("Tomorrow morning") == "en"

def test_stop_detection():
    assert is_stop("STOP") and is_stop("Stop please")
    assert is_stop("நிறுத்து") and is_stop("बंद करो")
    assert not is_stop("please stop the delivery")

def test_extract_slot_and_address():
    assert extract_reattempt("parso subah") == (2,"morning")
    assert extract_reattempt("tomorrow evening") == (1,"evening")
    data=extract_address("The address is wrong. It is Flat 302, Shanti Apartments, Sector 21, near SBI ATM, pincode 560038","Bengaluru")
    assert data["pincode"]=="560038" and data["landmark"]=="SBI ATM"
    assert "Flat 302" in data["line1"]
    tamil=extract_address("முகவரி தவறு. B-17, Green Park Extension, Hanuman temple அருகில், பின்கோடு 600020","Chennai")
    assert tamil["landmark"]=="Hanuman temple" and tamil["line1"]=="B-17, Green Park Extension"
    hinglish=extract_address("House 14, 2nd Cross, Kamaraj Nagar, Government school ke paas, pincode 110016","Delhi")
    assert hinglish["landmark"]=="Government school" and hinglish["line1"]=="House 14, 2nd Cross, Kamaraj Nagar"

def test_confirmation_with_punctuation():
    assert is_confirmation("हाँ, सही है") and is_confirmation("ஆம், சரி") and is_confirmation("Haan sahi hai")
    assert not is_confirmation("No, not correct")

def test_reattempt_validation():
    assert valid_reattempt(-1) is None
    assert valid_reattempt(4) is None

