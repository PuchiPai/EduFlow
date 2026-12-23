import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen


BASE_URL = "https://parseapi.back4app.com"


class ParseError(RuntimeError):
    def __init__(self, status, code, message):
        super().__init__(f"Back4app HTTP {status}, Parse {code}: {message}")
        self.code = code


class ParseClient:
    def __init__(self, app_id, master_key):
        self.headers = {
            "X-Parse-Application-Id": app_id,
            "X-Parse-Master-Key": master_key,
            "Content-Type": "application/json",
        }

    def request(self, method, path, body=None, **query):
        url = BASE_URL + path
        if query:
            url += "?" + urlencode(query)
        data = None if body is None else json.dumps(body).encode("utf-8")
        request = Request(url, data=data, headers=self.headers, method=method)
        try:
            with urlopen(request, timeout=30) as response:
                return json.load(response)
        except HTTPError as error:
            try:
                with error:
                    payload = json.load(error)
            except ValueError:
                payload = {}
            raise ParseError(error.code, payload.get("code"), payload.get("error", error.reason)) from None
        except (URLError, TimeoutError) as error:
            raise RuntimeError(f"Back4app is unreachable: {error}") from None

    def call(self, operation, params):
        return self.request("POST", f"/functions/{operation}", params)["result"]
