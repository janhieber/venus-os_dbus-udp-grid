# General
A quick and dirty adaption of [mr-manuel/venus-os_dbus-mqtt-grid](https://github.com/mr-manuel/venus-os_dbus-mqtt-grid) to receive data via UDP instead of MQTT.

Thanks to [mr-manuel](https://github.com/mr-manuel) for writing this!

Changes/advantages compared to venus-os_dbus-mqtt-grid:
* Receive data via raw UDP, simple and stupid
* Receive data directly, not relying on a MQTT broker
* Receive and publish data instantly, the original implementation does this 'only' every second

# Usage

See [mr-manuel/venus-os_dbus-mqtt-grid](https://github.com/mr-manuel/venus-os_dbus-mqtt-grid) for installation details.

Be aware, there is for sure stuff in the code which only works for my usage.
So you will need to change one or two things...

# Usage
I use it with ESPHome like this:
```yaml
script:
- id: send_udp
  parameters:
    msg: int
    host: string
    port: int
  then:
    - lambda: |-
          int sock = ::socket(AF_INET, SOCK_DGRAM, 0);
          struct sockaddr_in destination, source;
          destination.sin_family = AF_INET;
          destination.sin_port = htons(port);
          destination.sin_addr.s_addr = inet_addr(host.c_str());
          int n_bytes = ::sendto(sock, &msg, sizeof(msg), 0, reinterpret_cast<sockaddr*>(&destination), sizeof(destination));
          ::close(sock);

sensor:
  - platform: sml
    name: "eHZ Leistung"
    id: ehz_leistung
    sml_id: ir_sml
    obis_code: "1-0:16.7.0"
    unit_of_measurement: W
    accuracy_decimals: 0
    device_class: power
    state_class: measurement
    filters:
      - throttle: 0.5s
    on_value: 
      then:
        script.execute:
          id: send_udp
          msg: !lambda 'return static_cast<uint32_t>(x);'
          host: "192.168.178.4"
          port: 5000

```