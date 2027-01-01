[![hacs_badge](https://img.shields.io/badge/HACS-Default-orange.svg)](https://github.com/custom-components/hacs)

<p><a href="https://www.buymeacoffee.com/6rF5cQl" rel="nofollow" target="_blank"><img src="https://camo.githubusercontent.com/c070316e7fb193354999ef4c93df4bd8e21522fa/68747470733a2f2f696d672e736869656c64732e696f2f7374617469632f76312e7376673f6c6162656c3d4275792532306d6525323061253230636f66666565266d6573736167653d25463025394625413525413826636f6c6f723d626c61636b266c6f676f3d6275792532306d6525323061253230636f66666565266c6f676f436f6c6f723d7768697465266c6162656c436f6c6f723d366634653337" alt="Buy me a coffee" data-canonical-src="https://img.shields.io/static/v1.svg?label=Buy%20me%20a%20coffee&amp;message=%F0%9F%A5%A8&amp;color=black&amp;logo=buy%20me%20a%20coffee&amp;logoColor=white&amp;labelColor=b0c4de" style="max-width:100%;"></a></p>

# Home Assistant custom component for meteo alerts in Hungary

This custom component gathers regular and special meteo alerts from met.hu (valid only for Hungary).

The state of the sensor will be the highest current alert level. The name of the alert with highest alert level
will also be added into a dedicated attribute.

If met.hu cannot be reached, the sensor keeps the last known alerts for up to an hour and sets the `successful_poll`
attribute to `false`. After that it becomes `unavailable`, so that an outage is not shown as level 0, meaning no alerts.

The sensor will also report in attributes the values of all other meteo alerts and/or forecasts from next 12-24 hours, if there are any.

#### Installation
The easiest way to install it is through [HACS (Home Assistant Community Store)](https://github.com/hacs/integration),
search for <i>MET Alerts Hungary</i> in the Integrations.<br />

#### Configuration
Go to Settings > Devices & services > Add integration, and search for <i>Meteo Alert Hungary</i>.

| Setting | Default | Description |
| :---- | :------- | :----------- |
| District | | Budapest or a district, to report its current weather alerts |
| County | | county, to report its special meteo conditions, e.g. forecasts for the next 12-24 hours |
| Language of the alerts | `hu` | met.hu supports `hu` and `en` |

At least one of the district and the county is needed. If you don't want to combine the two but still want to have both,
add the integration twice, once with a district and once with a county. The settings can be changed later with the
Reconfigure option of the integration.

![Meteo alerts attributes](https://raw.githubusercontent.com/amaximus/met_alerts_hu/main/met_alerts_attrs.png)

#### Migrating from YAML
Sensors defined in `configuration.yaml` are imported automatically, keeping their names. Once imported, remove them from
`configuration.yaml`.

#### Lovelace UI
The following example displays the dominant alert and makes use of the non-standard custom button card (thus needs to be installed first via HACS->Frontend):
```
type: conditional
conditions:
  - entity: sensor.met_alerts
    state_not:
      - '0'
      - unavailable
card:
  type: custom:button-card
  size: 30px
  styles:
    label:
      - font-size: 90%
    card:
      - height: 80px
    icon:
      - color: >
          [[[
            var met_level = states['sensor.met_alerts'].state;
            if ( met_level == 0 ) {
              return "green";
            } else if ( met_level == 1 ) {
              return "var(--paper-item-icon-active-color)";
            } else if ( met_level == 2 ) {
              return "orange";
            } else if ( met_level == 3 ) {
              return "red";
            }
            return "black";
          ]]]
  label: >
    [[[
      var met_alert = states['sensor.met_alerts'].attributes.dominant_met_alert;
      return met_alert;
    ]]]
  show_label: true
  show_name: false
  entity: sensor.met_alerts
  color_type: icon
```

![Most dominant meteo alert example](https://raw.githubusercontent.com/amaximus/met_alerts_hu/main/met_alert.png)

The following example displays all alerts and it also makes use of the non-standard custom buitton card (please note that this height of the card
will allow only three alerts to be shown):
```
type: conditional
conditions:
  - entity: sensor.met_alerts
    state_not:
      - '0'
      - unavailable
card:
  type: custom:button-card
  size: 30px
  styles:
    label:
      - font-size: 90%
    card:
      - height: 80px
  label: >
    [[[
      var label = ""
      var icolor = "black"
      var met_alerts = states['sensor.met_alerts'].attributes.alerts;
      for (var k=0; k < states['sensor.met_alerts'].attributes.nr_of_alerts; k++) {
        if ( met_alerts[k].level == 1 ) {
          icolor = "var(--paper-item-icon-active-color)";
        } else if ( met_alerts[k].level == 2 ) {
          icolor = "orange";
        } else if ( met_alerts[k].level == 3 ) {
          icolor = "red";
        }
        label += `<ha-icon icon="` + met_alerts[k].icon +
                 `" style="width: 28px; height: 28px; color:` + icolor +
                  (states['sensor.met_alerts'].attributes.nr_of_alerts == 1 ? `; margin-bottom: 10px;">` : `;">`) +
                  `</ha-icon>&nbsp;` +
                  (states['sensor.met_alerts'].attributes.nr_of_alerts == 1 ? `<br>` : ``) +
                 `<span>` + met_alerts[k].type + `</span><br>`;
      }
      return label;
    ]]]
  show_label: true
  show_name: false
  show_icon: false
  entity: sensor.met_alerts
  color_type: icon
```
![All meteo alerts example](https://raw.githubusercontent.com/amaximus/met_alerts_hu/main/met_alert2.png)

## Thanks

Thanks to all the people who have contributed!

[![contributors](https://contributors-img.web.app/image?repo=amaximus/met_alerts_hu)](https://github.com/amaximus/met_alerts_hu/graphs/contributors)
