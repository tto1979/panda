#!/usr/bin/env python3
"""TOP: the comma three's internal panda (dos, F4, on USB): its first bootstubs, and DFU"""
import struct
import unittest
from unittest import mock

import panda
from panda import McuType, Panda, PandaDFU
from panda.python.usb import PandaUsbHandle

SERIAL = "0123456789abcdef01234567"


class FakeBootstub:
  """a bootstub's flasher (board/flasher.h) at the libusb handle"""
  def __init__(self, hw_type: bytes | None = None):
    self.hw_type = hw_type
    self.erased: list[int] = []
    self.written = b""
    self.requests: list[tuple[int, int]] = []

  def controlRead(self, request_type, request, value, index, length, timeout=0):
    if request == 0xc1 and self.hw_type is not None:
      return self.hw_type
    if request == 0xd6:
      return b"v1.7.3-12345678-RELEASE"
    return struct.pack("4s4sI", bytes([0xff, 0xff if request == 0xb0 else 0, request, request ^ 0xff]), b"\xde\xad\xd0\x0d", 0)

  def controlWrite(self, request_type, request, value, index, data, timeout=0):
    self.requests.append((request, value))
    if request == 0xb2:
      self.erased.append(value)

  def bulkWrite(self, endpoint, data, timeout=0):
    self.written += data

  def close(self):
    pass


def make_panda(hw_type: bytes | None = None, bcd_hw_type: bytes | None = None, bootstub: bool = True) -> Panda:
  p = Panda.__new__(Panda)
  p._handle = PandaUsbHandle(FakeBootstub(hw_type), bootstub_hw_type=bcd_hw_type)
  p._handle_open = True
  p._context = None
  p._serial = p._connect_serial = SERIAL
  p.bootstub = bootstub
  return p


class TestHwType(unittest.TestCase):
  def test_type_endpoint(self):
    for hw_type in Panda.SUPPORTED_DEVICES:
      for bootstub in (False, True):
        with self.subTest(hw_type=hw_type, bootstub=bootstub):
          p = make_panda(hw_type, bootstub=bootstub)
          self.assertEqual(p.get_type(), hw_type)
          self.assertEqual(p.get_mcu_type(), McuType.F4 if hw_type == Panda.HW_TYPE_DOS else McuType.H7)
          self.assertFalse(p.is_untyped_bootstub())

  def test_type_in_bcd_device(self):
    # August 2021 to March 2023
    for hw_type, mcu_type in ((Panda.HW_TYPE_DOS, McuType.F4), (Panda.HW_TYPE_RED_PANDA, McuType.H7)):
      p = make_panda(bcd_hw_type=hw_type)
      self.assertEqual(p.get_type(), hw_type)
      self.assertEqual(p.get_mcu_type(), mcu_type)
      self.assertFalse(p.is_untyped_bootstub())

  def test_first_bootstubs(self):
    p = make_panda()
    self.assertTrue(p.is_untyped_bootstub())
    self.assertEqual(p.get_mcu_type(), McuType.F4)
    self.assertEqual(p.get_dfu_serial(), PandaDFU.st_serial_to_dfu_serial(SERIAL, McuType.F4))

  def test_unknown_type_stays_unknown(self):
    # an H7 type we don't support, in bcdDevice: not an F4
    p = make_panda(bcd_hw_type=b"\x08")
    self.assertFalse(p.is_untyped_bootstub())
    with self.assertRaises(ValueError):
      p.get_mcu_type()
    # an app always reports its type
    p = make_panda(bootstub=False)
    self.assertFalse(p.is_untyped_bootstub())
    with self.assertRaises(ValueError):
      p.get_mcu_type()


class TestFlashFirstBootstub(unittest.TestCase):
  CODE = b"\x01\x02\x03\x04" * 0x4000  # 64 kB

  def _flash(self, comma_three: bool, p: Panda):
    with mock.patch.object(panda.python, "is_comma_three", return_value=comma_three), \
         mock.patch.object(Panda, "up_to_date", return_value=False), mock.patch.object(panda.python.os.path, "isfile", return_value=True):
      p.flash(code=self.CODE, reconnect=False)
    return p._handle._libusb_handle

  def test_flashed_over_usb_on_a_comma_three(self):
    bootstub = self._flash(True, make_panda())
    self.assertEqual(bootstub.erased, [1, 2, 3, 4])  # the app's sectors, 0 is the bootstub
    self.assertEqual(bootstub.written[:len(self.CODE)], self.CODE)
    self.assertNotIn(0xd1, [r for r, _ in bootstub.requests])  # no DFU, already in the bootstub

  def test_not_flashed_elsewhere(self):
    # it can be a white, grey or black panda's
    with self.assertRaisesRegex(AssertionError, "Unknown HW"):
      self._flash(False, make_panda())

  def test_unsupported_type_not_flashed(self):
    with self.assertRaisesRegex(AssertionError, "Unknown HW"):
      self._flash(True, make_panda(bcd_hw_type=b"\x08"))


class TestDfuOnUsb(unittest.TestCase):
  """ST's bootloader stays on the first interface it hears from: SPI isn't probed while an F4 is to show up on USB"""

  def test_wait_for_dfu(self):
    with mock.patch.object(PandaDFU, "usb_list", side_effect=[[], [], ["dfu"]]), mock.patch.object(PandaDFU, "spi_list") as spi_list:
      self.assertTrue(Panda.wait_for_dfu(None, timeout=5, spi=False))
      spi_list.assert_not_called()
    with mock.patch.object(PandaDFU, "usb_list", return_value=[]), mock.patch.object(PandaDFU, "spi_list", return_value=["spi"]) as spi_list:
      self.assertFalse(Panda.wait_for_dfu(None, timeout=0, spi=False))
      spi_list.assert_not_called()
      self.assertTrue(Panda.wait_for_dfu(None, timeout=0))
      spi_list.assert_called_once()

  def test_recover(self):
    for hw_type, spi in ((Panda.HW_TYPE_DOS, False), (None, False), (Panda.HW_TYPE_TRES, True)):
      with self.subTest(hw_type=hw_type), mock.patch.object(Panda, "reset") as reset, \
           mock.patch.object(Panda, "wait_for_dfu", return_value=False) as wait_for_dfu:
        p = make_panda(hw_type)
        dfu_serial = p.get_dfu_serial()
        self.assertFalse(p.recover(timeout=1))
        self.assertEqual(reset.call_args_list, [mock.call(enter_bootstub=True), mock.call(enter_bootloader=True)])
        wait_for_dfu.assert_called_once_with(dfu_serial, timeout=1, spi=spi)


if __name__ == "__main__":
  unittest.main()
