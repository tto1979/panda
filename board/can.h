#pragma once

#define PANDA_CAN_CNT 3U
#define PANDA_BUS_CNT 3U

#include "opendbc/safety/can.h"

// opendbc replaced CAN_PACKET_VERSION with a hash of can.h (opendbc #3209). This frozen F4/H7 firmware and its
// python (CAN_PACKET_VERSION = 4) keep the number, the CAN packet layout itself didn't change.
#ifndef CAN_PACKET_VERSION
#define CAN_PACKET_VERSION 4
#endif
