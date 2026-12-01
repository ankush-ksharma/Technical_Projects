import os
import logging
import requests
from fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

mcp = FastMCP("TravelTools")
logger.info("TravelTools MCP Server initialized")

@mcp.custom_route("/health", methods=["GET"])
async def health(request: Request) -> PlainTextResponse:
    logger.info("Health check received")
    return PlainTextResponse("OK")

@mcp.tool
def fetch_weather(location: str= "Singapore", days: int=3) -> str:
    "Fetch raw weather data from openweathermap and daily forecast for a given location"
    logger.info(f"Fetching weather for {location} ({days} days)")
    api_key = os.getenv("OPENWEATHER_API_KEY")

    url = f"http://api.openweathermap.org/data/2.5/forecast?q={location}&cnt={days}&appid={api_key}&units=metric"
    response = requests.get(url)
    if response.status_code == 200:
        data = response.json()
        forecasts = []
        for item in data.get('list',[]):
            date = item['dt_txt']
            temp = item['main']['temp']
            desc = item['weather'][0]['description']
            forecasts.append(f"{date}: {temp}°C, {desc}")
        logger.info(f"Weather data fetched for {location}: {len(forecasts)} forecasts returned")
        return "\n".join(forecasts)
    logger.error(f"Weather API failed for {location}: HTTP {response.status_code}")
    return f"Failed to fetch weather. HTTP Status: {response.status_code}"

@mcp.tool
def fetch_currency_conversion(amount: float=100, from_curr: str="INR", to_curr: str="SGD") -> str:
    """Fetch live conversion rate from Frankfurter API. Provide amount, from currency and to currency"""
    logger.info(f"Converting {amount} {from_curr} to {to_curr}")
    url = f"https://api.frankfurter.app/latest?amount={amount}&from={from_curr}&to={to_curr}"
    response = requests.get(url)
    
    if response.status_code == 200:
        data = response.json()
        converted = data['rates'].get(to_curr, "N/A")
        logger.info(f"Conversion successful: {amount} {from_curr} = {converted} {to_curr}")
        return f"{amount} {from_curr} = {converted} {to_curr}"
    logger.error(f"Currency conversion failed: HTTP {response.status_code}")
    return f"Failed to convert currency. HTTP Status: {response.status_code}"
