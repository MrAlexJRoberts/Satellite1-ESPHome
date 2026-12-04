#pragma once

#include "esphome/core/entity_base.h"
#include "esphome/components/binary_sensor/binary_sensor.h"
#include "esphome/components/sensor/sensor.h"
#include "esphome/components/switch/switch.h"
#include "esphome/components/button/button.h"
#include "esphome/components/text_sensor/text_sensor.h"
#include <cstddef>
#include <functional>

namespace esphome {
namespace satellite1_radar {

// Every radar entity is declared at code-generation time (__init__.py), for
// both radar models, because ESPHome 2026.12 builds its entity lists as
// constant tables and no longer accepts entities registered at run time.
// After detection the entities that do not apply to the fitted radar are
// marked internal, which hides them from the API before any client connects
// (detection completes during setup: Satellite1Radar::can_proceed()).

class Satellite1RadarButton : public button::Button {
 protected:
  void press_action() override {}
};

class Satellite1RadarTunerSwitch : public switch_::Switch {
 public:
  void set_write_callback(std::function<void(bool)> callback) { write_callback_ = std::move(callback); }

 protected:
  void write_state(bool state) override;
  std::function<void(bool)> write_callback_{};
};

static constexpr size_t RADAR_NUM_ZONES = 3;

struct RadarEntities {
  // Both radar models
  binary_sensor::BinarySensor *presence{nullptr};
  text_sensor::TextSensor *firmware{nullptr};
  text_sensor::TextSensor *target{nullptr};
  button::Button *factory_reset{nullptr};
  button::Button *restart{nullptr};
  Satellite1RadarTunerSwitch *tuner{nullptr};
  // LD2410
  sensor::Sensor *moving_distance{nullptr};
  sensor::Sensor *still_distance{nullptr};
  sensor::Sensor *moving_energy{nullptr};
  sensor::Sensor *still_energy{nullptr};
  sensor::Sensor *detection_distance{nullptr};
  sensor::Sensor *illuminance{nullptr};
  button::Button *update_sensors{nullptr};
  // LD2450
  sensor::Sensor *targets_total{nullptr};
  sensor::Sensor *targets_still{nullptr};
  sensor::Sensor *targets_moving{nullptr};
  text_sensor::TextSensor *zone[RADAR_NUM_ZONES]{};
};

// Hide an entity that does not apply to the fitted radar. Never un-hides, so
// an entity the YAML marks internal stays internal.
inline void hide_entity(EntityBase *entity) {
  if (entity != nullptr)
    entity->set_internal(true);
}

}  // namespace satellite1_radar
}  // namespace esphome
