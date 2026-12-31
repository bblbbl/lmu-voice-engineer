"""What push-to-talk is bound to, in a form that can be stored in the settings."""

from dataclasses import dataclass, field
from typing import Any

from .keys import KEY_CODES


@dataclass(frozen=True)
class KeyboardBinding:
    key: str  # A name from KEY_CODES.

    def __post_init__(self) -> None:
        if self.key not in KEY_CODES:
            raise ValueError(f"Unknown key: {self.key!r}")

    def __str__(self) -> str:
        return f"key {self.key}"


@dataclass(frozen=True)
class ControllerBinding:
    """A button of a wheel, button box or gamepad.

    `product` identifies the model, so the binding survives a change of USB
    port, but two devices of the same model cannot be told apart.
    """

    product: str
    button: int  # Counted from 1, as Windows shows them.
    name: str = field(default="controller", compare=False)

    def __post_init__(self) -> None:
        if not isinstance(self.product, str) or not isinstance(self.name, str):
            raise ValueError("Controller product and name must be strings")
        if type(self.button) is not int or self.button < 1:
            raise ValueError(f"Invalid controller button: {self.button!r}")

    def __str__(self) -> str:
        return f"button {self.button} of {self.name}"


Binding = KeyboardBinding | ControllerBinding


def binding_to_dict(binding: Binding) -> dict[str, Any]:
    if isinstance(binding, KeyboardBinding):
        return {"type": "keyboard", "key": binding.key}
    return {
        "type": "controller",
        "product": binding.product,
        "button": binding.button,
        "name": binding.name,
    }


def binding_from_dict(data: Any) -> Binding:
    """Raises ValueError if the data does not describe a binding."""
    try:
        if data["type"] == "keyboard":
            return KeyboardBinding(data["key"])
        if data["type"] == "controller":
            return ControllerBinding(
                data["product"], data["button"], data.get("name", "controller")
            )
    except (KeyError, TypeError) as error:
        raise ValueError(f"Invalid binding: {data!r}") from error
    raise ValueError(f"Unknown binding type: {data['type']!r}")
