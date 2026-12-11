import httpx
from pydantic import BaseModel, SecretStr


class GeminiError(Exception):
    pass


class GeminiUnavailable(GeminiError):
    pass


class GeminiTimeout(GeminiError):
    pass


class GeminiClient:
    def __init__(self, api_key: SecretStr, model: str):
        self.api_key = api_key
        self.model = model

    def generate(self, instruction: str, data: str, *, schema: type[BaseModel] | None = None) -> str:
        key = self.api_key.get_secret_value().strip()
        if not key:
            raise GeminiUnavailable("GEMINI_API_KEY is required")

        body = {
            "systemInstruction": {"parts": [{"text": instruction}]},
            "contents": [{"role": "user", "parts": [{"text": data}]}],
        }
        if schema is not None:
            body["generationConfig"] = {
                "responseMimeType": "application/json",
                "responseJsonSchema": schema.model_json_schema(),
            }

        try:
            response = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                headers={"x-goog-api-key": key},
                json=body,
                timeout=httpx.Timeout(90.0, connect=5.0),
            )
            response.raise_for_status()
            candidate = response.json()["candidates"][0]
            if candidate.get("finishReason") != "STOP":
                raise GeminiError("Gemini did not finish generating a response")
            result = "".join(
                part.get("text", "") for part in candidate["content"]["parts"] if not part.get("thought")
            ).strip()
        except httpx.TimeoutException:
            raise GeminiTimeout("Gemini request timed out") from None
        except httpx.HTTPError:
            raise GeminiError("Gemini request failed") from None
        except (ValueError, KeyError, IndexError, TypeError, AttributeError):
            raise GeminiError("Gemini returned an invalid response") from None
        if not result:
            raise GeminiError("Gemini returned an empty response")
        return result
