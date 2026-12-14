import adafruit_sht4x
import adafruit_sgp40
import adafruit_ssd1306
import digitalio
import board
from sensirion_gas_index_algorithm.voc_algorithm import VocAlgorithm
from time import sleep
from PIL import Image, ImageDraw, ImageFont


class TempSensor:
    def __init__(self, i2c, skipinit=False):
        print("SHT41: Initializing")
        self._sht = adafruit_sht4x.SHT4x(i2c)
        self.reset(verbose=True)

        print(f"SHT41: Serial Number {hex(self._sht.serial_number)}")
        if not skipinit:
            self.set_mode(adafruit_sht4x.Mode.HIGHHEAT_1S, verbose=True)
            print("SHT41: Doing 5 heat pulses")
            for _ in range(5):
                _ = self.measure(verbose=True)
        self.set_mode(adafruit_sht4x.Mode.NOHEAT_HIGHPRECISION, verbose=True)

    def set_mode(self, mode, verbose=False):
        if verbose:
            print(f"SHT41: Mode set [{adafruit_sht4x.Mode.string[mode]}]")
        self._sht.mode = mode

    def measure(self, verbose=False):
        tempc, rh = self._sht.measurements
        if verbose:
            print(f"SHT41: Temp {tempc:.1f} RH {rh:.0f}")
        return tempc, rh

    def reset(self, verbose=False):
        if verbose:
            print("SHT41: Resetting")
        self._sht.reset()


class VocSensor:
    def __init__(self, i2cbus, skipinit=False):
        print("SGP40: Initializing")
        self._sgp = adafruit_sgp40.SGP40(i2cbus)
        self._vocalgorithm = VocAlgorithm()
        # self._vocalgorithm.vocalgorithm_init()

        if not skipinit:
            # initial measurement just to get the sensor running
            print("SGP40: Running 5 init measurements")
            for i in range(5):
                _ = self._sgp.measure_raw()
        print("SGP40: Done")

    def turn_heater_off(self):
        self._sgp._command_buffer[0] = 0x36
        self._sgp._command_buffer[1] = 0x15
        self._sgp._read_word_from_command(readlen=None)

    def measure(self, tempc=25.0, rh=50.0):
        vocraw = self._sgp.measure_raw(temperature=tempc, relative_humidity=rh)
        vocindex = self._vocalgorithm.process(vocraw)
        state0, state1 = self._vocalgorithm.get_states()
        return vocraw, vocindex, state0, state1

    def setalgostate(self, state0, state1):
        print("Loading last VOC state")
        self._vocalgorithm.set_states(state0, state1)


class Display:
    def __init__(self, i2c):
        print("Display: Initializing...", end="")
        self._disp = adafruit_ssd1306.SSD1306_I2C(128, 32, i2c)
        self._enabled = True

        # reduce display brightness

        self._disp.write_cmd(adafruit_ssd1306.SET_VCOM_DESEL)
        self._disp.write_cmd(0x0 << 4)
        #    upper 4 bits can be value 0-3

        self._disp.write_cmd(adafruit_ssd1306.SET_PRECHARGE)
        self._disp.write_cmd(0x1 << 4 | 0xF)
        #     upper 4 bits are phase 2 period: 1-15 (pixel charge)
        #     lower 4 bits are phase 1 period: 1-15 (pixel discharge)

        self._disp.contrast(2)

        self._image = Image.new("1", (self._disp.width, self._disp.height))
        self._draw = ImageDraw.Draw(self._image)
        self._fonts = {
            12: ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 12
            ),
            16: ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 16
            ),
            14: ImageFont.truetype(
                "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf", 14
            ),
        }

        self.clear()
        print()

    @property
    def enabled(self):
        return self._enabled

    @enabled.setter
    def enabled(self, en):
        if self._enabled != en:
            self._enabled = en
            if not self._enabled:
                self.clear()

    def clear_buffer(self):
        self._draw.rectangle(
            (0, 0, self._disp.width, self._disp.height), outline=0, fill=0
        )

    def update(self):
        self._disp.image(self._image)
        self._disp.show()

    def clear(self):
        self.clear_buffer()
        self.update()

    def add_text(self, xypos, text, fontsize):
        self._draw.text(xypos, text, font=self._fonts[fontsize], fill=255)


class FanControl:
    def __init__(self):
        self._pin = digitalio.DigitalInOut(board.D24)
        self._pin.direction = digitalio.Direction.OUTPUT
        self._pin.value = False
        self._enabled = False

        print("Fan Init:", end="")
        print("on...", end="")
        self.enabled = True
        sleep(1)
        print("off...", end="")
        self.enabled = False
        print()

    @property
    def enabled(self):
        return self._enabled

    @enabled.setter
    def enabled(self, en):
        if self._enabled != en:
            print(f"Changing Fan State: {en}")
            self._enabled = en
            self._pin.value = self._enabled
