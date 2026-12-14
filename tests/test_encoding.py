"""Tests for UTF-8 encoding with non-ASCII characters like ₹."""

import json
import pytest
from pathlib import Path
import tempfile


def test_rupee_symbol_write_and_read():
    """Test that we can write and read a file containing ₹ symbol."""
    
    # Create a temporary file
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', delete=False, suffix='.json') as f:
        temp_path = f.name
        
        # Write JSON with rupee symbol
        data = {
            "role": "Data Analyst",
            "location": "Bangalore",
            "salary_range": "₹8,00,000 - ₹12,00,000",
            "currency": "INR",
            "currency_symbol": "₹",
        }
        
        json.dump(data, f, ensure_ascii=False, indent=2)
    
    # Read it back
    with open(temp_path, 'r', encoding='utf-8') as f:
        loaded_data = json.load(f)
    
    # Verify rupee symbol is preserved
    assert loaded_data["currency_symbol"] == "₹"
    assert "₹" in loaded_data["salary_range"]
    
    # Clean up
    Path(temp_path).unlink()


def test_various_unicode_characters():
    """Test various Unicode characters in different languages."""
    
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', delete=False, suffix='.json') as f:
        temp_path = f.name
        
        data = {
            "currencies": {
                "INR": "₹",
                "EUR": "€",
                "GBP": "£",
                "JPY": "¥",
            },
            "locations": {
                "india": "बेंगलूरु",  # Bangalore in Hindi
                "china": "北京",       # Beijing in Chinese
                "japan": "東京",       # Tokyo in Japanese
            },
            "emojis": {
                "analysis": "📊",
                "salary": "💰",
                "skills": "🛠️",
            }
        }
        
        json.dump(data, f, ensure_ascii=False, indent=2)
    
    # Read it back
    with open(temp_path, 'r', encoding='utf-8') as f:
        loaded_data = json.load(f)
    
    # Verify all Unicode characters are preserved
    assert loaded_data["currencies"]["INR"] == "₹"
    assert loaded_data["currencies"]["EUR"] == "€"
    assert loaded_data["locations"]["india"] == "बेंगलूरु"
    assert loaded_data["locations"]["china"] == "北京"
    assert loaded_data["emojis"]["analysis"] == "📊"
    
    # Clean up
    Path(temp_path).unlink()


def test_ensure_ascii_false_in_json_dump():
    """Verify that ensure_ascii=False preserves Unicode characters."""
    
    data = {"currency": "₹", "amount": 100000}
    
    # With ensure_ascii=True (default), ₹ becomes \u20b9
    ascii_output = json.dumps(data, ensure_ascii=True)
    assert "₹" not in ascii_output
    assert "\\u20b9" in ascii_output
    
    # With ensure_ascii=False, ₹ is preserved
    unicode_output = json.dumps(data, ensure_ascii=False)
    assert "₹" in unicode_output
    assert "\\u20b9" not in unicode_output
