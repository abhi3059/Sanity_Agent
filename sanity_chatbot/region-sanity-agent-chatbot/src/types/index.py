from typing import TypedDict, Union, List

class Command(TypedDict):
    type: str
    payload: dict

class Response(TypedDict):
    success: bool
    message: str
    data: Union[dict, List[dict], None]