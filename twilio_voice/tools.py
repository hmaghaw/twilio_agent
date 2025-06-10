import datetime

def find_current_time() -> str:
    """Get the current date and time"""
    now = datetime.datetime.now()
    return now.strftime("It's %I:%M %p on %A, %B %d, %Y")

def find_current_weather(location: str = None) -> str:
    """Get the current weather for a location"""
    if not location:
        return "Please specify a location for the weather."
    
    try:
        # This is a placeholder - you'll need to implement actual weather API call
        # For example, using OpenWeatherMap API
        return f"The weather in {location} is currently sunny and 72°F"
    except Exception as e:
        return f"Sorry, I couldn't get the weather for {location}"
