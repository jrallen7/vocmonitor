#!/home/jrallen/env/bin/python3

import datetime
from zoneinfo import ZoneInfo
import os
import sys
import tomllib
from time import sleep, time
import sqlite3
import argparse
import board
import components
import logging


def update(now):
    tempc, rh = tempsensor.measure()
    vocraw, vocindex, vocstatemean, vocstatestd = vocsensor.measure(tempc, rh)

    # Turn filter on if VOC high, only check every 5 seconds
    if now.second % 5 == 0:
        if vocindex >= 150 and not fan.enabled:
            fan.enabled = True
        elif vocindex < 140 and fan.enabled:
            fan.enabled = False

    timedatestring = now.isoformat(timespec="milliseconds")
    tempstring = f"T {tempc:.0f} RH {rh:.0f}"
    vocstring = f"V {vocraw} {vocindex} {vocstatemean} {vocstatestd}"
    filterstring = f"F {fan.enabled}"

    display.clear_buffer()
    display.add_text((0, 0), tempstring, 16)
    display.add_text((0, 17), vocstring, 16)
    display.update()

    logstring = " ".join([timedatestring, tempstring, vocstring, filterstring])
    print(logstring)

    dbcur.execute(
        "INSERT INTO vocmonitor VALUES(?,?,?,?,?,?,?,?)",
        [
            now.timestamp(),
            tempc,
            rh,
            vocraw,
            vocindex,
            vocstatemean,
            vocstatestd,
            fan.enabled,
        ],
    )
    dbcon.commit()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--initdb", action="store_true")
    parser.add_argument("--skipinit", action="store_true")
    args = parser.parse_args()

    pathroot = os.path.normpath(os.path.join(sys.path[0], ".."))
    pathuser = os.path.expanduser("~")

    with open(os.path.join(pathroot, "config.toml"), "rb") as f:
        configdata = tomllib.load(f)

    # initialize devices
    i2cbus = board.I2C()
    tempsensor = components.TempSensor(i2cbus, args.skipinit)
    vocsensor = components.VocSensor(i2cbus, args.skipinit)
    display = components.Display(i2cbus)

    fan = components.FanControl()

    timestamp_start = time()

    print("Connecting to database...", end="")
    dbcon = sqlite3.connect(os.path.join("/home/jrallen/bambu.db"))
    dbcur = dbcon.cursor()

    if args.initdb:
        print("Reinitializing VOC table")
        dbcur.execute("DROP TABLE IF EXISTS vocmonitor")
        dbcur.execute(
            "CREATE TABLE vocmonitor("
            "timestamp REAL, "
            "temp REAL, "
            "rh REAL, "
            "vocraw INTEGER, "
            "vocindex INTEGER, "
            "vocstatemean INTEGER, "
            "vocstatestd INTEGER, "
            "filter INTEGER"
            ")"
        )

        vocstate = None
    else:
        timestamp_lastvocstate, vocstatemean, vocstatestd = dbcur.execute(
            "SELECT timestamp,vocstatemean,vocstatestd FROM vocmonitor "
            "ORDER BY timestamp DESC LIMIT 1"
        ).fetchone()
        print()
        foo = (timestamp_start - timestamp_lastvocstate) / 60
        print("Last VOC state {:.1f} min ago".format(foo))
        if foo < 10:
            print("Loading state from database")
            vocstate = (vocstatemean, vocstatestd)
            vocsensor.setalgostate(vocstatemean, vocstatestd)
        else:
            print("VOC Algorithm starting fresh")

    try:
        while True:
            tpreupdate = time()
            update(datetime.datetime.now(tz=ZoneInfo("America/Chicago")))
            tpostupdate = time()

            dtime = 1.0 - 0.0002 - (tpostupdate - tpreupdate)
            # print(f"{dtime:0.3f}")
            if dtime > 0:
                sleep(dtime)
    except Exception as ex:
        # logging.error('
        pass
    finally:
        print("\nShutting down...")
        print("Pruning database...")
        dbcur.execute(
            "DELETE FROM vocmonitor WHERE timestamp < (unixepoch()-30*24*60*60)"
        )
        dbcon.commit()
        dbcur.execute("VACUUM")
        dbcur.execute("ANALYZE")
        print("Closing database")
        dbcon.commit()
        dbcon.close()
        print("Turning Fan Off")
        fan.enabled = False
        while not i2cbus.try_lock():
            pass
        i2cbus.unlock()
        tempsensor.reset()
        print("SGP40: Turning heater off...")
        vocsensor.turn_heater_off()
        print("Display: Clearing")
        display.clear()
