#!/usr/bin/env python

from gi.repository import GLib  # pyright: ignore[reportMissingImports]
import platform
import logging
import sys
import os
from time import sleep, time
import configparser  # for config/ini file
import _thread
import socket
import struct

# import Victron Energy packages
sys.path.insert(1, os.path.join(os.path.dirname(__file__), "ext", "velib_python"))
from vedbus import VeDbusService  # noqa: E402
from ve_utils import get_vrm_portal_id  # noqa: E402


# get values from config.ini file
try:
    config_file = (os.path.dirname(os.path.realpath(__file__))) + "/config.ini"
    if os.path.exists(config_file):
        config = configparser.ConfigParser()
        config.read(config_file)
    else:
        print('ERROR:The "' + config_file + '" is not found. Did you copy or rename the "config.sample.ini" to "config.ini"? The driver restarts in 60 seconds.')
        sleep(60)
        sys.exit()

except Exception:
    exception_type, exception_object, exception_traceback = sys.exc_info()
    file = exception_traceback.tb_frame.f_code.co_filename
    line = exception_traceback.tb_lineno
    print(f"Exception occurred: {repr(exception_object)} of type {exception_type} in {file} line #{line}")
    print("ERROR:The driver restarts in 60 seconds.")
    sleep(60)
    sys.exit()


# Get logging level from config.ini
# ERROR = shows errors only
# WARNING = shows ERROR and warnings
# INFO = shows WARNING and running functions
# DEBUG = shows INFO and data/values
if "DEFAULT" in config and "logging" in config["DEFAULT"]:
    if config["DEFAULT"]["logging"] == "DEBUG":
        logging.basicConfig(level=logging.DEBUG)
    elif config["DEFAULT"]["logging"] == "INFO":
        logging.basicConfig(level=logging.INFO)
    elif config["DEFAULT"]["logging"] == "ERROR":
        logging.basicConfig(level=logging.ERROR)
    else:
        logging.basicConfig(level=logging.WARNING)
else:
    logging.basicConfig(level=logging.WARNING)


# get timeout
if "DEFAULT" in config and "timeout" in config["DEFAULT"]:
    timeout = int(config["DEFAULT"]["timeout"])
else:
    timeout = 60

# get power range per phase
if "DEFAULT" in config and "power_threshold_per_phase" in config["DEFAULT"]:
    power_threshold_per_phase = int(config["DEFAULT"]["power_threshold_per_phase"])
else:
    power_threshold_per_phase = 230 * 100  # 230 V * 100 A

class DbusUDPGridService:
    def __init__(self):
        servicename = "com.victronenergy.grid.udp_grid_" + str(config["DEFAULT"]["device_instance"])
        self._dbusservice = VeDbusService(servicename, register=False)

        # Create the management objects, as specified in the ccgx dbus-api document
        self._dbusservice.add_path("/Mgmt/ProcessName", __file__)
        self._dbusservice.add_path(
            "/Mgmt/ProcessVersion",
            "Unkown version, and running on Python " + platform.python_version(),
        )
        self._dbusservice.add_path("/Mgmt/Connection", "UDP Grid service")

        # Create the mandatory objects
        self._dbusservice.add_path("/DeviceInstance", str(config["DEFAULT"]["device_instance"]))
        self._dbusservice.add_path("/ProductId", 0xFFFF)
        self._dbusservice.add_path("/ProductName", "UDP Grid")
        self._dbusservice.add_path("/CustomName", "UDP Grid")
        self._dbusservice.add_path("/FirmwareVersion", "0.1 (20251112)")
        # self._dbusservice.add_path('/HardwareVersion', '')
        self._dbusservice.add_path("/Connected", 1)

        self._dbusservice.add_path("/Latency", None)

        # formatting
        def _kwh(p, v):
            return str("%.2f" % v) + "kWh"

        def _a(p, v):
            return str("%.1f" % v) + "A"

        def _w(p, v):
            return str("%i" % v) + "W"

        def _v(p, v):
            return str("%.2f" % v) + "V"

        def _hz(p, v):
            return str("%.4f" % v) + "Hz"

        def _n(p, v):
            return str("%i" % v)

        self._dbusservice.add_path("/Ac/Power", "0", gettextcallback=_w, writeable=True)
        self._dbusservice.add_path("/Ac/Current", "0", gettextcallback=_a, writeable=True)
        self._dbusservice.add_path("/Ac/Voltage", "0", gettextcallback=_v, writeable=True)
        self._dbusservice.add_path("/Ac/Energy/Forward", None, gettextcallback=_kwh, writeable=True)
        self._dbusservice.add_path("/Ac/Energy/Reverse", None, gettextcallback=_kwh, writeable=True)

        self._dbusservice.add_path("/Ac/L1/Power", "0", gettextcallback=_w, writeable=True)
        self._dbusservice.add_path("/Ac/L1/Current", "0", gettextcallback=_a, writeable=True)
        self._dbusservice.add_path("/Ac/L1/Voltage", "0", gettextcallback=_v, writeable=True)
        self._dbusservice.add_path("/Ac/L1/Frequency", None, gettextcallback=_hz, writeable=True)
        self._dbusservice.add_path("/Ac/L1/PowerFactor", None, gettextcallback=_n, writeable=True)
        self._dbusservice.add_path("/Ac/L1/Energy/Forward", None, gettextcallback=_kwh, writeable=True)
        self._dbusservice.add_path("/Ac/L1/Energy/Reverse", None, gettextcallback=_kwh, writeable=True)

        self._dbusservice.add_path("/UpdateIndex", "0", writeable=True)

        # register VeDbusService after all paths where added
        self._dbusservice.register()

    def onData(self, data):
        power = float(struct.unpack("<i", data)[0])
        print(data)
        if abs(power) > power_threshold_per_phase:
            logging.error(f"Power is out of range: {power}.")
            logging.debug("UDP payload: " + str(data))
            return

        self._dbusservice["/Ac/Power"] = power
        self._dbusservice["/Ac/Voltage"] = float(config["DEFAULT"]["voltage"])
        self._dbusservice["/Ac/Current"] = 0

        self._dbusservice["/Ac/L1/Power"] = power
        self._dbusservice["/Ac/L1/Voltage"] = float(config["DEFAULT"]["voltage"])
        self._dbusservice["/Ac/L1/Current"] = 0

        # increment UpdateIndex - to show that new data is available
        index = int(self._dbusservice["/UpdateIndex"]) + 1  # increment index
        if index > 255:  # maximum value of the index
            index = 0  # overflow from 255 to 0
        self._dbusservice["/UpdateIndex"] = index
        print(index)

def main():
    _thread.daemon = True  # allow the program to quit

    from dbus.mainloop.glib import (
        DBusGMainLoop,
    )  # pyright: ignore[reportMissingImports]

    # Have a mainloop, so we can send/receive asynchronous calls to and from dbus
    DBusGMainLoop(set_as_default=True)

    # UDP
    server_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    server_socket.bind(('', int(config["UDP"]["port"])))

    # Receive once
    _, _ = server_socket.recvfrom(4)
    server_socket.setblocking(False)  # non-blocking

    service = DbusUDPGridService()

    # Watch UDP socket in GLib loop

    # Callback when data is ready
    def on_udp_data(source, condition):
        if condition & GLib.IO_IN:
            try:
                data, addr = server_socket.recvfrom(4)
                if addr[0] != '192.168.178.5':
                    logging.error(f"Unexpected client IP: {addr[0]}")
                    return

                # Emit D-Bus signal
                service.onData(data)

            except BlockingIOError:
                pass
        return True  # continue watching
    
    GLib.io_add_watch(server_socket.fileno(), GLib.IO_IN, on_udp_data)


    logging.info("Connected to dbus and switching over to GLib.MainLoop() (= event based)")
    mainloop = GLib.MainLoop()
    mainloop.run()

if __name__ == "__main__":
    main()
