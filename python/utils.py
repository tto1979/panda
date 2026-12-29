import os
import logging
from functools import cache

# set up logging
LOGLEVEL = os.environ.get('LOGLEVEL', 'INFO').upper()
logger = logging.getLogger('panda')
logger.setLevel(LOGLEVEL)

handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter('%(message)s'))
logger.addHandler(handler)


@cache
def is_comma_three() -> bool:
  """TOP: are we running on a comma three (tici), whose internal panda is a dos (F4, on USB)?"""
  try:
    with open("/sys/firmware/devicetree/base/model") as f:
      return f.read().strip("\x00\n") == "comma tici"
  except OSError:
    return False
