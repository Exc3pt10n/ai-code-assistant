"use strict";

function rabattFuer(code, warenwert) {
  if (code === "PROZENT10") return Math.round(warenwert * 0.1);
  return 0;
}

module.exports = { rabattFuer };
