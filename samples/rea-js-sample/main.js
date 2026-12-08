"use strict";

function chargesAfterShot(charges, aiming) {
  if (!aiming || charges <= 0) return charges;
  return charges - 1;
}

console.log(chargesAfterShot(8, true));
