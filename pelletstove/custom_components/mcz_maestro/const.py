"""Constants for the MCZ Maestro integration."""

DOMAIN = "mcz_maestro"

CONF_HOST = "host"
CONF_PORT = "port"
CONF_INTERFACE = "interface"
CONF_SCAN_INTERVAL = "scan_interval"

DEFAULT_HOST = "192.168.120.1"
DEFAULT_PORT = 81
DEFAULT_SCAN_INTERVAL = 15  # seconds

# WebSocket message types (first field in pipe-delimited frame)
MSG_TYPE_INFO = "01"
MSG_TYPE_STRING_DATA = "AA"
MSG_TYPE_PING = "PING"

# Commands sent to the stove
CMD_GET_INFO = "C|RecuperoInfo"
CMD_WRITE = "C|WriteParametri"
CMD_DIAGNOSTICS = "C|Diagnostica"

# Frame field indices in the "01|..." info message (1-based, index 0 is msg type)
# Maps field name -> (frame_index, value_type)
# value_type: "int", "temperature" (hex/2), "timespan", "3way", "brazier", "onoff"
FRAME_FIELDS = {
    "Stove_State":                  (1,  "int"),
    "Fan_State":                    (2,  "int"),
    "DuctedFan1":                   (3,  "int"),
    "DuctedFan2":                   (4,  "int"),
    "Fume_Temperature":             (5,  "int"),
    "Ambient_Temperature":          (6,  "temperature"),
    "Puffer_Temperature":           (7,  "temperature"),
    "Boiler_Temperature":           (8,  "temperature"),
    "NTC3_Temperature":             (9,  "temperature"),
    "Candle_Condition":             (10, "int"),
    "ACTIVE_Set":                   (11, "int"),
    "RPM_Fam_Fume":                 (12, "int"),
    "RPM_WormWheel_Set":            (13, "int"),
    "RPM_WormWheel_Live":           (14, "int"),
    "3WayValve":                    (15, "3way"),
    "Pump_PWM":                     (16, "int"),
    "Brazier":                      (17, "brazier"),
    "Profile":                      (18, "int"),
    "Modbus_Address":               (19, "int"),
    "Active_Mode":                  (20, "int"),
    "Active_Live":                  (21, "int"),
    "Control_Mode":                 (22, "int"),
    "Eco_Mode":                     (23, "int"),
    "Silent_Mode":                  (24, "int"),
    "Chronostat":                   (25, "int"),
    "Temperature_Setpoint":         (26, "temperature"),
    "Boiler_Setpoint":              (27, "temperature"),
    "Temperature_Motherboard":      (28, "temperature"),
    "Power_Level":                  (29, "int"),
    "FirmwareVersion":              (30, "int"),
    "DatabaseID":                   (31, "int"),
    "Date_Time_Hours":              (32, "int"),
    "Date_Time_Minutes":            (33, "int"),
    "Date_Day_Of_Month":            (34, "int"),
    "Date_Month":                   (35, "int"),
    "Date_Year":                    (36, "int"),
    "Total_Operating_Hours":        (37, "timespan"),
    "Hours_Of_Operation_In_Power1": (38, "timespan"),
    "Hours_Of_Operation_In_Power2": (39, "timespan"),
    "Hours_Of_Operation_In_Power3": (40, "timespan"),
    "Hours_Of_Operation_In_Power4": (41, "timespan"),
    "Hours_Of_Operation_In_Power5": (42, "timespan"),
    "Hours_To_Service":             (43, "int"),
    "Minutes_To_Switch_Off":        (44, "int"),
    "Number_Of_Ignitions":          (45, "int"),
    "Active_Temperature":           (46, "int"),
    "Pellet_Sensor":                (47, "int"),
    "Celcius_Or_Fahrenheit":        (48, "int"),
    "Sound_Effects":                (49, "int"),
    "Sleep":                        (50, "int"),
    "Mode":                         (51, "int"),
    "WifiSondeTemperature1":        (52, "int"),
    "WifiSondeTemperature2":        (53, "int"),
    "WifiSondeTemperature3":        (54, "int"),
    "SetPuffer":                    (56, "int"),
    "SetBoiler":                    (57, "int"),
    "SetHealth":                    (58, "int"),
    "Return_Temperature":           (59, "temperature"),
    "AntiFreeze":                   (60, "int"),
}

# Stove states that mean "on" (flame burning or starting)
STOVE_ON_STATES = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 31, 40, 41, 42, 43}

# Stove state descriptions
STOVE_STATES = {
    0: "Off",
    1: "Checking hot or cold",
    2: "Cleaning cold",
    3: "Loading Pellets Cold",
    4: "Start 1 Cold",
    5: "Start 2 Cold",
    6: "Cleaning Hot",
    7: "Loading Pellets Hot",
    8: "Start 1 Hot",
    9: "Start 2 Hot",
    10: "Stabilising",
    11: "Power 1",
    12: "Power 2",
    13: "Power 3",
    14: "Power 4",
    15: "Power 5",
    30: "Diagnostics",
    31: "On",
    40: "Extinguishing",
    41: "Cooling",
    42: "Cleaning Low",
    43: "Cleaning High",
    44: "Unlocking Screw",
    45: "Auto Eco",
    46: "Standby",
    48: "Diagnostics",
    49: "Loading Auger",
    50: "Error A01 - Ignition failed",
    51: "Error A02 - No flame",
    52: "Error A03 - Tank overheating",
    53: "Error A04 - Flue gas temperature too high",
    54: "Error A05 - Duct obstruction / Wind",
    55: "Error A06 - Bad printing",
    56: "Error A09 - Smoke probe",
    57: "Error A11 - Gear motor",
    58: "Error A13 - Motherboard temperature",
    59: "Error A14 - Defect active",
    60: "Error A18 - Water temp alarm",
    61: "Error A19 - Faulty water probe",
    62: "Error A20 - Failure of auxiliary probe",
    63: "Error A21 - Pressure switch alarm",
    64: "Error A22 - Room probe fault",
    65: "Error A23 - Brazier closing fault",
    66: "Error A12 - Motor reducer controller failure",
    67: "Error A17 - Endless screw jam",
    69: "Waiting for security alarms",
}

# Command IDs for WriteParametri
CMD_ID = {
    "Temperature_Setpoint": 42,
    "Boiler_Setpoint":      51,
    "Chronostat":           1111,
    "Chronostat_T1":        1108,
    "Chronostat_T2":        1109,
    "Chronostat_T3":        1110,
    "Power_Level":          36,
    "Silent_Mode":          45,
    "Active_Mode":          35,
    "Eco_Mode":             41,
    "Sound_Effects":        50,
    "Power":                34,  # on=1, off=40
    "Fan_State":            37,
    "DuctedFan1":           38,
    "DuctedFan2":           39,
    "Control_Mode":         40,
    "Profile":              149,
    "Celsius_Fahrenheit":   49,
    "Sleep":                57,
    "Summer_Mode":          58,
    "Pellet_Sensor":        148,
    "AntiFreeze":           154,
}
