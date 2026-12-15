"""Common device association for scene controls."""
from homeassistant.helpers.update_coordinator import CoordinatorEntity


class PatternControl(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, entry, field):
        super().__init__(entry.runtime_data)
        self.light = entry.runtime_data.light
        self._attr_device_info = self.light.device_info
        self._attr_unique_id = f"{entry.unique_id}_{field}"

    @property
    def available(self):
        return super().available and self.light.entity_id is not None
