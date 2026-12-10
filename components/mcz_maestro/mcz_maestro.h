#pragma once

#include <cstdlib>
#include <cstring>
#include <queue>
#include <string>
#include <vector>

#include "esphome/core/component.h"
#include "esphome/components/binary_sensor/binary_sensor.h"
#include "esphome/components/wifi/wifi_component.h"

#include <esp_http_client.h>
#include <esp_websocket_client.h>

namespace esphome {
namespace mcz_maestro {

static const char *TAG = "mcz_maestro";

enum LinkMode : uint8_t {
  LINK_HA = 0,
  LINK_DIRECT = 1,
  LINK_OFFLINE = 2,
};

const char *link_mode_text_for_mode(LinkMode mode);

struct MaestroState {
  bool valid = false;
  uint8_t stove_state = 0;
  bool power = false;
  uint8_t power_level = 0;
  int16_t control_mode = -1;
  int16_t fan_mode = -1;
  bool eco_mode = false;
  float temperature_setpoint = 0.0f;
  float ambient_temperature = 0.0f;
  float fume_temperature = 0.0f;
  float boiler_temperature = 0.0f;
  float puffer_temperature = 0.0f;
  float return_temperature = 0.0f;
  uint16_t fume_fan_rpm = 0;
  uint16_t worm_rpm = 0;
  uint16_t pump_pwm = 0;
};

class MaestroComponent : public Component {
 public:
  void set_host(const std::string &host) { this->host_ = host; }
  void set_port(uint16_t port) { this->port_ = port; }
  void set_update_interval(uint32_t interval_ms) { this->update_interval_ms_ = interval_ms; }
  void set_ha_api(const std::string &host, uint16_t port, const std::string &token) {
    this->ha_api_host_ = host;
    this->ha_api_port_ = port;
    this->ha_token_ = token;
  }
  void set_ha_poll_interval(uint32_t interval_ms) { this->ha_poll_interval_ms_ = interval_ms; }
  void set_ha_entities(const std::string &connected, const std::string &released) {
    this->ha_connected_entity_ = connected;
    this->ha_released_entity_ = released;
  }
  void set_ha_connected_binary_sensor(binary_sensor::BinarySensor *sensor) { this->ha_connected_ = sensor; }
  void set_auto_takeover(bool enabled) { this->auto_takeover_ = enabled; }

  void set_link_mode(uint8_t mode) { this->link_mode_ = static_cast<LinkMode>(mode); }

  uint8_t link_mode() const { return static_cast<uint8_t>(this->link_mode_); }
  const char *link_mode_text() const { return link_mode_text_for_mode(this->link_mode_); }
  bool ws_connected() const { return this->ws_connected_; }
  bool ha_api_reachable() const { return this->ha_api_reachable_; }
  bool ha_stove_connected() const { return this->ha_stove_connected_; }
  bool ha_stove_released() const { return this->ha_stove_released_; }
  bool has_state() const { return this->state_.valid; }

  const MaestroState &state() const { return this->state_; }
  const char *stove_state_text() const;
  bool on_stove_net();

  void refresh();
  void set_power(bool on);
  void set_power_level(uint8_t level);
  void set_temperature_setpoint(float celsius);
  void set_control_mode(uint8_t mode);
  void set_fan_mode(uint8_t mode);
  void set_eco_mode(bool on);

  float get_temperature_setpoint() const { return this->state_.temperature_setpoint; }
  float get_ambient_temperature() const { return this->state_.ambient_temperature; }
  float get_fume_temperature() const { return this->state_.fume_temperature; }
  uint8_t get_power_level() const { return this->state_.power_level; }
  uint8_t get_fan_mode() const { return this->state_.fan_mode >= 0 ? static_cast<uint8_t>(this->state_.fan_mode) : 0; }
  int16_t get_control_mode() const { return this->state_.control_mode; }
  bool get_power() const { return this->state_.power; }
  bool get_eco_mode() const { return this->state_.eco_mode; }

  void setup() override;
  void dump_config() override;
  void loop() override;

 protected:
  static void ws_event_handler(void *arg, esp_event_base_t base, int32_t event_id, void *event_data);

 private:
  bool on_wifi();
  void update_link();

  void update_ws_client();
  void start_ws_client();
  void stop_ws_client();
  void handle_ws_data(esp_websocket_event_data_t *data);
  void parse_info_frame(const std::string &message);
  std::vector<std::string> split(const std::string &text, char delim);
  long parse_hex_field(const std::vector<std::string> &fields, size_t idx);
  float parse_temp_field(const std::vector<std::string> &fields, size_t idx);
  void enqueue_command(const std::string &command);
  void drain_commands();
  void send_get_info();
  void write_param(const char *name, int value);

  void update_ha_api();
  bool ha_api_enabled() const { return !this->ha_api_host_.empty() && !this->ha_token_.empty(); }
  bool ha_api_request(const char *method, const char *path, const char *body, std::string *response);
  bool ha_api_get_state(const char *entity_id, bool *on);
  bool ha_api_call_service(const char *domain, const char *service);

  std::string host_;
  uint16_t port_ = 81;
  uint32_t update_interval_ms_ = 15000;

  std::string ha_api_host_;
  uint16_t ha_api_port_ = 8123;
  std::string ha_token_;
  uint32_t ha_poll_interval_ms_ = 5000;
  bool ha_api_reachable_ = false;
  bool ha_stove_connected_ = false;
  bool ha_stove_released_ = false;
  uint32_t last_ha_poll_ms_ = 0;
  std::string ha_connected_entity_ = "binary_sensor.mcz_stove_connected";
  std::string ha_released_entity_ = "binary_sensor.mcz_stove_released";
  binary_sensor::BinarySensor *ha_connected_ = nullptr;
  bool auto_takeover_ = false;
  uint32_t takeover_since_ms_ = 0;
  bool release_pending_ = false;
  uint32_t release_pending_since_ms_ = 0;
  bool resume_requested_ = false;
  uint32_t ha_down_since_ms_ = 0;
  uint32_t ha_up_since_ms_ = 0;

  LinkMode link_mode_ = LINK_HA;
  LinkMode offline_restore_mode_ = LINK_HA;

  esp_websocket_client_handle_t ws_client_ = nullptr;
  bool ws_connected_ = false;
  uint32_t last_poll_ms_ = 0;
  MaestroState state_;
  std::queue<std::string> commands_;
};

const char *link_mode_text_for_mode(LinkMode mode) {
  switch (mode) {
    case LINK_HA: return "HA";
    case LINK_DIRECT: return "DIRECT";
    case LINK_OFFLINE: return "OFFLINE";
    default: return "UNKNOWN";
  }
}

const char *MaestroComponent::stove_state_text() const {
  if (!this->state_.valid)
    return "UNKNOWN";
  switch (this->state_.stove_state) {
    case 0: return "Off";
    case 1: return "Checking hot or cold";
    case 2: return "Cleaning cold";
    case 3: return "Loading pellets cold";
    case 4: return "Start 1 cold";
    case 5: return "Start 2 cold";
    case 6: return "Cleaning hot";
    case 7: return "Loading pellets hot";
    case 8: return "Start 1 hot";
    case 9: return "Start 2 hot";
    case 10: return "Stabilising";
    case 11: return "Power 1";
    case 12: return "Power 2";
    case 13: return "Power 3";
    case 14: return "Power 4";
    case 15: return "Power 5";
    case 30: return "Diagnostics";
    case 31: return "On";
    case 40: return "Extinguishing";
    case 41: return "Cooling";
    case 42: return "Cleaning low";
    case 43: return "Cleaning high";
    case 44: return "Unlocking screw";
    case 45: return "Auto eco";
    case 46: return "Standby";
    case 48: return "Diagnostics";
    case 49: return "Loading auger";
    case 69: return "Waiting for security alarms";
    default:
      if (this->state_.stove_state >= 50 && this->state_.stove_state <= 68)
        return "Error";
      return "Unknown";
  }
}

void MaestroComponent::setup() {
  this->link_mode_ = LINK_HA;
}

void MaestroComponent::dump_config() {
  ESP_LOGCONFIG(TAG, "MCZ Maestro host=%s:%u update=%lums", this->host_.c_str(),
                static_cast<unsigned int>(this->port_), static_cast<unsigned long>(this->update_interval_ms_));
  ESP_LOGCONFIG(TAG, "  HA API configured: %s", this->ha_api_host_.empty() ? "no" : "yes");
}

void MaestroComponent::loop() {
  this->update_link();
  this->update_ws_client();
  this->drain_commands();
  this->update_ha_api();
}

bool MaestroComponent::on_wifi() {
  auto *wifi = wifi::global_wifi_component;
  return wifi != nullptr && wifi->is_connected();
}

bool MaestroComponent::on_stove_net() {
  static uint32_t last_check_ms = 0;
  static bool cached = false;
  if (millis() - last_check_ms < 1000)
    return cached;
  last_check_ms = millis();
  cached = false;
  auto *wifi = wifi::global_wifi_component;
  if (wifi == nullptr || !wifi->is_connected())
    return false;
  network::IPAddress ip = wifi->get_ip_address();
  if (!ip.is_set() || !ip.is_ip4())
    return false;
  char buf[16];
  cached = strncmp(ip.str_to(buf), "192.168.120.", 12) == 0;
  return cached;
}

void MaestroComponent::update_link() {
  if (!this->on_wifi()) {
    if (this->link_mode_ != LINK_OFFLINE) {
      ESP_LOGW(TAG, "WiFi disconnected");
      this->stop_ws_client();
      this->offline_restore_mode_ = this->link_mode_;
      this->link_mode_ = LINK_OFFLINE;
    }
    return;
  }

  if (!this->on_stove_net()) {
    // Connected, but not on the stove subnet: direct control is impossible.
    if (this->link_mode_ == LINK_OFFLINE)
      this->link_mode_ = this->offline_restore_mode_;
    if (this->link_mode_ == LINK_DIRECT) {
      ESP_LOGW(TAG, "Left stove subnet, returning to HA mode");
      this->stop_ws_client();
      this->link_mode_ = LINK_HA;
    }
    return;
  }

  if (this->link_mode_ == LINK_OFFLINE) {
    this->link_mode_ = this->offline_restore_mode_;
  }

  if (this->link_mode_ == LINK_DIRECT && this->ha_api_enabled()) {
    if (!this->ha_stove_released_) {
      if (!this->release_pending_) {
        this->release_pending_ = true;
        this->release_pending_since_ms_ = millis();
        ESP_LOGW(TAG, "Requesting stove release from HA");
        this->ha_api_call_service("mcz_maestro", "release_stove");
      } else if (millis() - this->release_pending_since_ms_ > 15000) {
        ESP_LOGW(TAG, "HA release timed out, taking over anyway");
        this->release_pending_ = false;
        this->ha_stove_released_ = true;
      }
    } else {
      this->release_pending_ = false;
    }
  } else {
    this->release_pending_ = false;
  }

  if (this->link_mode_ == LINK_HA && this->ha_api_enabled() && this->ha_stove_released_ &&
      !this->resume_requested_) {
    this->resume_requested_ = true;
    ESP_LOGW(TAG, "Requesting stove resume from HA");
    this->ha_api_call_service("mcz_maestro", "resume_stove");
  } else if (this->link_mode_ != LINK_HA) {
    this->resume_requested_ = false;
  }

  // HA-priority arbitration: HA keeps the stove socket whenever it is
  // reachable. DIRECT is only a fallback for HA outages.
  if (this->ha_api_enabled()) {
    if (this->link_mode_ == LINK_HA && !this->ha_api_reachable_) {
      if (this->ha_down_since_ms_ == 0) {
        this->ha_down_since_ms_ = millis();
      } else if (millis() - this->ha_down_since_ms_ > 60000) {
        ESP_LOGW(TAG, "HA API unreachable for 60s, taking over");
        this->ha_down_since_ms_ = 0;
        this->link_mode_ = LINK_DIRECT;
      }
    } else {
      this->ha_down_since_ms_ = 0;
    }

    if (this->link_mode_ == LINK_DIRECT && this->ha_api_reachable_) {
      if (this->ha_up_since_ms_ == 0) {
        this->ha_up_since_ms_ = millis();
      } else if (millis() - this->ha_up_since_ms_ > 30000) {
        ESP_LOGW(TAG, "HA API reachable again, yielding to HA");
        this->ha_up_since_ms_ = 0;
        this->link_mode_ = LINK_HA;
      }
    } else {
      this->ha_up_since_ms_ = 0;
    }
  }

  if (this->link_mode_ == LINK_HA && this->auto_takeover_ && this->ha_connected_ != nullptr) {
    if (!this->ha_connected_->state) {
      if (this->takeover_since_ms_ == 0)
        this->takeover_since_ms_ = millis();
      if (millis() - this->takeover_since_ms_ > 30000) {
        ESP_LOGW(TAG, "HA stove link down, taking over");
        this->takeover_since_ms_ = 0;
        this->link_mode_ = LINK_DIRECT;
      }
    } else {
      this->takeover_since_ms_ = 0;
    }
  } else if (this->link_mode_ == LINK_DIRECT && this->ha_api_reachable_ && this->ha_stove_connected_) {
    ESP_LOGW(TAG, "HA reports stove connected, returning to HA mode");
    this->link_mode_ = LINK_HA;
  }
}

void MaestroComponent::update_ws_client() {
  bool should_run = this->link_mode_ == LINK_DIRECT && this->on_stove_net() && !this->release_pending_;
  if (should_run && this->ws_client_ == nullptr) {
    this->start_ws_client();
  } else if (!should_run && this->ws_client_ != nullptr) {
    this->stop_ws_client();
  }

  if (this->ws_client_ != nullptr && this->ws_connected_ &&
      millis() - this->last_poll_ms_ >= this->update_interval_ms_) {
    this->send_get_info();
    this->last_poll_ms_ = millis();
  }
}

void MaestroComponent::start_ws_client() {
  char uri[64];
  snprintf(uri, sizeof(uri), "ws://%s:%u", this->host_.c_str(), this->port_);
  esp_websocket_client_config_t config = {};
  config.uri = uri;
  config.buffer_size = 4096;
  config.task_stack = 6144;
  config.task_prio = 5;
  config.network_timeout_ms = 10000;
  config.reconnect_timeout_ms = 5000;
  config.ping_interval_sec = 5;
  config.pingpong_timeout_sec = 2;
  this->ws_client_ = esp_websocket_client_init(&config);
  if (this->ws_client_ == nullptr) {
    ESP_LOGE(TAG, "Failed to init WS client");
    return;
  }
  esp_websocket_register_events(this->ws_client_, WEBSOCKET_EVENT_ANY, ws_event_handler, this);
  esp_err_t err = esp_websocket_client_start(this->ws_client_);
  if (err != ESP_OK) {
    ESP_LOGE(TAG, "Failed to start WS client: %s", esp_err_to_name(err));
    esp_websocket_client_destroy(this->ws_client_);
    this->ws_client_ = nullptr;
  }
}

void MaestroComponent::stop_ws_client() {
  if (this->ws_client_ != nullptr) {
    esp_websocket_client_stop(this->ws_client_);
    esp_websocket_client_destroy(this->ws_client_);
    this->ws_client_ = nullptr;
  }
  this->ws_connected_ = false;
}

void MaestroComponent::ws_event_handler(void *arg, esp_event_base_t base, int32_t event_id, void *event_data) {
  auto *self = static_cast<MaestroComponent *>(arg);
  auto *data = static_cast<esp_websocket_event_data_t *>(event_data);
  switch (event_id) {
    case WEBSOCKET_EVENT_CONNECTED:
      self->ws_connected_ = true;
      self->last_poll_ms_ = 0;
      ESP_LOGI(TAG, "Stove WS connected");
      break;
    case WEBSOCKET_EVENT_DISCONNECTED:
      self->ws_connected_ = false;
      ESP_LOGW(TAG, "Stove WS disconnected");
      break;
    case WEBSOCKET_EVENT_DATA:
      if (data != nullptr && data->op_code == WS_TRANSPORT_OPCODES_TEXT && data->data_len > 0) {
        self->handle_ws_data(data);
      }
      break;
    case WEBSOCKET_EVENT_ERROR:
      ESP_LOGW(TAG, "Stove WS error");
      break;
    default:
      break;
  }
}

void MaestroComponent::handle_ws_data(esp_websocket_event_data_t *data) {
  std::string message(reinterpret_cast<const char *>(data->data_ptr), data->data_len);
  ESP_LOGD(TAG, "WS rx %u bytes: %.120s", static_cast<unsigned int>(data->data_len), message.c_str());
  if (message.rfind("01|", 0) == 0) {
    this->parse_info_frame(message);
  }
}

std::vector<std::string> MaestroComponent::split(const std::string &text, char delim) {
  std::vector<std::string> out;
  size_t start = 0;
  while (true) {
    size_t pos = text.find(delim, start);
    if (pos == std::string::npos) {
      out.push_back(text.substr(start));
      break;
    }
    out.push_back(text.substr(start, pos - start));
    start = pos + 1;
  }
  return out;
}

long MaestroComponent::parse_hex_field(const std::vector<std::string> &fields, size_t idx) {
  if (idx >= fields.size())
    return -1;
  const std::string &raw = fields[idx];
  if (raw.empty())
    return -1;
  char *end = nullptr;
  long value = std::strtol(raw.c_str(), &end, 16);
  if (end == raw.c_str())
    return -1;
  return value;
}

float MaestroComponent::parse_temp_field(const std::vector<std::string> &fields, size_t idx) {
  long value = this->parse_hex_field(fields, idx);
  return value < 0 ? 0.0f : static_cast<float>(value) / 2.0f;
}

void MaestroComponent::parse_info_frame(const std::string &message) {
  auto fields = this->split(message, '|');
  if (fields.size() < 31)
    return;

  this->state_.valid = true;
  this->state_.stove_state = static_cast<uint8_t>(this->parse_hex_field(fields, 1));
  this->state_.fan_mode = static_cast<int16_t>(this->parse_hex_field(fields, 2));
  this->state_.fume_fan_rpm = static_cast<uint16_t>(this->parse_hex_field(fields, 12));
  this->state_.worm_rpm = static_cast<uint16_t>(this->parse_hex_field(fields, 14));
  this->state_.pump_pwm = static_cast<uint16_t>(this->parse_hex_field(fields, 16));
  this->state_.ambient_temperature = this->parse_temp_field(fields, 6);
  this->state_.puffer_temperature = this->parse_temp_field(fields, 7);
  this->state_.boiler_temperature = this->parse_temp_field(fields, 8);
  this->state_.control_mode = static_cast<int16_t>(this->parse_hex_field(fields, 22));
  this->state_.eco_mode = this->parse_hex_field(fields, 23) == 1;
  this->state_.temperature_setpoint = this->parse_temp_field(fields, 26);

  // Fume_Temperature (idx 5) is sent as a plain int, not half-degrees
  long fume_temp = this->parse_hex_field(fields, 5);
  this->state_.fume_temperature = fume_temp >= 0 ? static_cast<float>(fume_temp) : 0.0f;

  static const uint8_t on_states[] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13,
                                      14, 15, 31, 40, 41, 42, 43};
  this->state_.power = false;
  for (uint8_t s : on_states) {
    if (this->state_.stove_state == s) {
      this->state_.power = true;
      break;
    }
  }

  long power_level = this->parse_hex_field(fields, 29);
  if (power_level >= 11 && power_level <= 15)
    power_level -= 10;
  this->state_.power_level = power_level >= 1 && power_level <= 5 ? static_cast<uint8_t>(power_level) : 0;

  this->state_.return_temperature = this->parse_temp_field(fields, 59);
}

void MaestroComponent::enqueue_command(const std::string &command) {
  this->commands_.push(command);
}

void MaestroComponent::drain_commands() {
  while (!this->commands_.empty()) {
    std::string command = this->commands_.front();
    this->commands_.pop();
    if (this->ws_client_ != nullptr && this->ws_connected_) {
      ESP_LOGD(TAG, "WS tx: %s", command.c_str());
      int len = esp_websocket_client_send_text(this->ws_client_, command.c_str(), command.size(), portMAX_DELAY);
      if (len < 0)
        ESP_LOGW(TAG, "Failed to send command: %s", command.c_str());
    }
  }
}

void MaestroComponent::send_get_info() { this->enqueue_command("C|RecuperoInfo"); }

void MaestroComponent::write_param(const char *name, int value) {
  static const std::pair<const char *, int> cmd_ids[] = {
    {"Power", 34}, {"Power_Level", 36}, {"Temperature_Setpoint", 42},
    {"Control_Mode", 40}, {"Fan_State", 37}, {"Eco_Mode", 41},
  };
  for (const auto &entry : cmd_ids) {
    if (strcmp(name, entry.first) == 0) {
      char command[64];
      snprintf(command, sizeof(command), "C|WriteParametri|%d|%d", entry.second, value);
      this->enqueue_command(command);
      return;
    }
  }
  ESP_LOGW(TAG, "Unknown command %s", name);
}

void MaestroComponent::refresh() { this->send_get_info(); }
void MaestroComponent::set_power(bool on) { this->write_param("Power", on ? 1 : 40); }
void MaestroComponent::set_power_level(uint8_t level) { this->write_param("Power_Level", level); }
void MaestroComponent::set_temperature_setpoint(float celsius) { this->write_param("Temperature_Setpoint", static_cast<int>(celsius * 2)); }
void MaestroComponent::set_control_mode(uint8_t mode) { this->write_param("Control_Mode", mode); }
void MaestroComponent::set_fan_mode(uint8_t mode) { this->write_param("Fan_State", mode); }
void MaestroComponent::set_eco_mode(bool on) { this->write_param("Eco_Mode", on ? 1 : 0); }

void MaestroComponent::update_ha_api() {
  if (this->ha_api_host_.empty() || this->ha_token_.empty())
    return;
  // The HA API address is only routable from the stove subnet.
  if (!this->on_stove_net()) {
    this->ha_api_reachable_ = false;
    return;
  }
  if (millis() - this->last_ha_poll_ms_ < this->ha_poll_interval_ms_)
    return;
  this->last_ha_poll_ms_ = millis();
  bool connected = false;
  bool released = false;
  if (this->ha_api_get_state(this->ha_connected_entity_.c_str(), &connected))
    this->ha_stove_connected_ = connected;
  if (this->ha_api_get_state(this->ha_released_entity_.c_str(), &released))
    this->ha_stove_released_ = released;
}

bool MaestroComponent::ha_api_request(const char *method, const char *path, const char *body, std::string *response) {
  char url[160];
  snprintf(url, sizeof(url), "http://%s:%u%s", this->ha_api_host_.c_str(), this->ha_api_port_, path);
  esp_http_client_config_t config = {};
  config.url = url;
  config.timeout_ms = 2000;
  config.method = strcmp(method, "POST") == 0 ? HTTP_METHOD_POST : HTTP_METHOD_GET;
  esp_http_client_handle_t client = esp_http_client_init(&config);
  if (client == nullptr)
    return false;
  std::string auth = "Bearer " + this->ha_token_;
  esp_http_client_set_header(client, "Authorization", auth.c_str());
  if (body != nullptr) {
    esp_http_client_set_header(client, "Content-Type", "application/json");
    esp_http_client_set_post_field(client, body, strlen(body));
  }
  esp_err_t err = esp_http_client_perform(client);
  bool ok = err == ESP_OK && esp_http_client_get_status_code(client) >= 200 && esp_http_client_get_status_code(client) < 300;
  if (ok && response != nullptr) {
    char buffer[1024];
    int len = esp_http_client_read(client, buffer, sizeof(buffer) - 1);
    if (len > 0) {
      buffer[len] = '\0';
      *response = buffer;
    }
  }
  esp_http_client_cleanup(client);
  return ok;
}

bool MaestroComponent::ha_api_get_state(const char *entity_id, bool *on) {
  char path[128];
  snprintf(path, sizeof(path), "/api/states/%s", entity_id);
  std::string response;
  bool ok = this->ha_api_request("GET", path, nullptr, &response);
  this->ha_api_reachable_ = ok;
  if (!ok || on == nullptr)
    return false;
  if (response.find("\"state\":\"on\"") != std::string::npos) {
    *on = true;
    return true;
  }
  if (response.find("\"state\":\"off\"") != std::string::npos) {
    *on = false;
    return true;
  }
  return false;
}

bool MaestroComponent::ha_api_call_service(const char *domain, const char *service) {
  char path[128];
  snprintf(path, sizeof(path), "/api/services/%s/%s", domain, service);
  return this->ha_api_request("POST", path, "{}", nullptr);
}

}  // namespace mcz_maestro
}  // namespace esphome
