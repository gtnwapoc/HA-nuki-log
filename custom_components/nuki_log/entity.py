"""Gemeinsame Basis der Entitäten."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import NukiLockLog, NukiLogCoordinator
from .log_entry import DEVICE_MODELS


class NukiLogEntity(CoordinatorEntity[NukiLogCoordinator]):
    """Eine Entität pro Nuki-Gerät."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: NukiLogCoordinator, smartlock_id: int, key: str
    ) -> None:
        super().__init__(coordinator)
        self._smartlock_id = smartlock_id
        self._attr_translation_key = key
        self._attr_unique_id = f"{smartlock_id}_{key}"
        lock = coordinator.data[smartlock_id]
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(smartlock_id))},
            name=lock.name,
            manufacturer="Nuki",
            model=DEVICE_MODELS.get(lock.device_type, "Nuki"),
        )

    @property
    def lock_log(self) -> NukiLockLog | None:
        return self.coordinator.data.get(self._smartlock_id)

    @property
    def available(self) -> bool:
        return super().available and self.lock_log is not None

    @property
    def language(self) -> str:
        return self.hass.config.language
