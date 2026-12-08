/**
 * The Antiguan Experience checkout.
 * Visual calendar of compatible cruise calls. Price is checked again on the server.
 */
(function () {
  var root = document.getElementById("experience-booking");
  if (!root) return;

  var PRICE = 109;
  var MAX = 8;
  var API = "https://bookings.cadizshoreexcursions.com";
  var calls = [];
  var byDate = {};
  var monthCursor = null;
  var selectedDate = "";
  var selectedShip = "";

  function slug(name) {
    return name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "ship";
  }

  function money(cents) {
    var dollars = cents / 100;
    return "$" + (cents % 100 === 0 ? String(dollars) : dollars.toFixed(2));
  }

  function cents(guests) {
    return Math.round(PRICE * guests * 100);
  }

  function deadline(iso) {
    var parts = iso.split("-").map(Number);
    var dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
    dt.setUTCDate(dt.getUTCDate() - 14);
    return dt.toISOString().slice(0, 10);
  }

  function longDate(iso) {
    var parts = iso.split("-").map(Number);
    var dt = new Date(Date.UTC(parts[0], parts[1] - 1, parts[2]));
    return dt.toLocaleDateString("en-GB", { day: "numeric", month: "long", year: "numeric", timeZone: "UTC" });
  }

  function readQuery() {
    var params = new URLSearchParams(window.location.search);
    var date = params.get("date") || "";
    var ship = params.get("ship") || "";
    if (byDate[date]) {
      selectedDate = date;
      var names = byDate[date];
      if (names.length === 1) selectedShip = names[0];
      else if (names.indexOf(ship) !== -1) selectedShip = ship;
      var bits = date.split("-").map(Number);
      monthCursor = new Date(bits[0], bits[1] - 1, 1);
    }
  }

  var kept = { name: "", email: "", phone: "", consent: false, guests: 1 };

  function remember() {
    var guestsEl = document.getElementById("anu-guests");
    var nameEl = document.getElementById("anu-name");
    if (!nameEl && !guestsEl) return;
    kept.guests = Math.max(1, Math.min(MAX, parseInt((guestsEl || {}).value || String(kept.guests), 10) || 1));
    kept.name = nameEl ? nameEl.value : kept.name;
    kept.email = (document.getElementById("anu-email") || {}).value || kept.email;
    kept.phone = (document.getElementById("anu-phone") || {}).value || kept.phone;
    kept.consent = !!(document.getElementById("anu-consent") || {}).checked;
  }

  function paint() {
    remember();
    var guests = kept.guests;
    var total = cents(guests);
    var ships = selectedDate ? byDate[selectedDate] : [];
    var shipOptions = ships
      .map(function (name) {
        return '<option value="' + name.replace(/"/g, "&quot;") + '"' + (name === selectedShip ? " selected" : "") + ">" + name + "</option>";
      })
      .join("");
    var year = monthCursor.getFullYear();
    var month = monthCursor.getMonth();
    var label = monthCursor.toLocaleDateString("en-GB", { month: "long", year: "numeric" });
    var first = new Date(year, month, 1);
    var startPad = (first.getDay() + 6) % 7;
    var days = new Date(year, month + 1, 0).getDate();
    var cells = "";
    for (var i = 0; i < startPad; i += 1) cells += '<span class="anu-day anu-empty"></span>';
    for (var day = 1; day <= days; day += 1) {
      var iso = year + "-" + String(month + 1).padStart(2, "0") + "-" + String(day).padStart(2, "0");
      var open = !!byDate[iso];
      var chosen = iso === selectedDate;
      var style = chosen
        ? "background:#0f5a38;color:#fff;border-color:#0f5a38;"
        : open
          ? "background:#e5f4ea;color:#145c32;border-color:#1f7a45;"
          : "background:#f3f4f6;color:#9ca3af;";
      cells +=
        '<button type="button" class="anu-day" data-date="' +
        iso +
        '" ' +
        (open ? "" : 'aria-disabled="true"') +
        ' style="border:1px solid #e5e7eb;border-radius:10px;min-height:42px;' +
        style +
        '">' +
        day +
        "</button>";
    }
    var details = "";
    if (selectedDate && selectedShip) {
      var cancelOn = deadline(selectedDate);
      details =
        '<div class="mt-5 space-y-3">' +
        '<p><strong>4 hours.</strong> $109 per person. Lunch and drinks included.</p>' +
        "<p>Meet at Cheers Restaurant, Heritage Quay. Leave the pier, pass the security checkpoint near the taxi dispatch desk, and meet your guide at the restaurant. The coach does not collect you from the ship. Times are Antigua local time, which can differ from the time on the ship.</p>" +
        "<p><strong>Free cancellation until " +
        longDate(cancelOn) +
        ".</strong> That is 14 days before this cruise date. From that day the payment is not refunded. If we cannot provide the excursion, the card is refunded in full.</p>" +
        '<label class="block text-sm font-semibold">Passengers (1–' +
        MAX +
        ')<input id="anu-guests" type="number" min="1" max="' +
        MAX +
        '" value="' +
        guests +
        '" class="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2" /></label>' +
        '<p class="text-lg font-semibold">Total ' +
        money(total) +
        "</p>" +
        '<label class="block text-sm">Name<input id="anu-name" required value="' +
        kept.name.replace(/"/g, "&quot;") +
        '" class="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2" /></label>' +
        '<label class="block text-sm">Email<input id="anu-email" type="email" required value="' +
        kept.email.replace(/"/g, "&quot;") +
        '" class="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2" /></label>' +
        '<label class="block text-sm">Phone<input id="anu-phone" required value="' +
        kept.phone.replace(/"/g, "&quot;") +
        '" class="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2" /></label>' +
        '<label class="flex gap-2 text-sm items-start"><input id="anu-consent" type="checkbox" class="mt-1"' +
        (kept.consent ? " checked" : "") +
        ' /> <span>I agree to the booking conditions shown above.</span></label>' +
        '<p id="anu-error" class="text-sm text-red-700" hidden></p>' +
        '<button type="submit" id="anu-pay" class="btn-ocean text-white font-semibold px-5 py-3 rounded-full">Continue to booking</button>' +
        "</div>";
    } else if (selectedDate) {
      details = '<p class="mt-4 text-sm">Choose your ship for ' + longDate(selectedDate) + ".</p>";
    }
    root.innerHTML =
      '<form id="anu-form">' +
      '<p class="text-sm text-gray-600 mb-3">Green dates can be reserved. We confirm your place by email.</p>' +
      '<div class="flex items-center justify-between mb-3">' +
      '<button type="button" data-month="-1" class="px-3 py-1 rounded-full border" aria-label="Previous month">‹</button>' +
      "<strong>" +
      label +
      "</strong>" +
      '<button type="button" data-month="1" class="px-3 py-1 rounded-full border" aria-label="Next month">›</button>' +
      "</div>" +
      '<div style="display:grid;grid-template-columns:repeat(7,1fr);gap:6px;text-align:center;">' +
      cells +
      "</div>" +
      (ships.length
        ? '<label class="block mt-4 text-sm font-semibold">Ship<select id="anu-ship" class="mt-1 w-full rounded-xl border border-gray-200 px-3 py-2">' +
          shipOptions +
          "</select></label>"
        : "") +
      details +
      "</form>";
    var shipEl = document.getElementById("anu-ship");
    if (shipEl && !selectedShip && ships.length === 1) selectedShip = ships[0];
  }

  function showError(msg) {
    var el = document.getElementById("anu-error");
    if (!el) return;
    el.hidden = !msg;
    el.textContent = msg || "";
  }

  root.addEventListener("click", function (event) {
    var monthBtn = event.target.closest("[data-month]");
    if (monthBtn) {
      event.preventDefault();
      monthCursor.setMonth(monthCursor.getMonth() + Number(monthBtn.getAttribute("data-month")));
      paint();
      return;
    }
    var dayBtn = event.target.closest("[data-date]");
    if (!dayBtn || dayBtn.getAttribute("aria-disabled") === "true") return;
    selectedDate = dayBtn.getAttribute("data-date");
    var names = byDate[selectedDate] || [];
    selectedShip = names.length === 1 ? names[0] : "";
    paint();
  });

  root.addEventListener("change", function (event) {
    if (event.target && event.target.id === "anu-ship") {
      selectedShip = event.target.value;
      paint();
    }
    if (event.target && event.target.id === "anu-guests") {
      remember();
      var totalEl = root.querySelector("p.text-lg");
      if (totalEl) totalEl.textContent = "Total " + money(cents(kept.guests));
    }
  });

  root.addEventListener("submit", function (event) {
    event.preventDefault();
    showError("");
    var guests = Math.max(1, Math.min(MAX, parseInt((document.getElementById("anu-guests") || {}).value || "1", 10) || 1));
    var name = ((document.getElementById("anu-name") || {}).value || "").trim();
    var email = ((document.getElementById("anu-email") || {}).value || "").trim();
    var phone = ((document.getElementById("anu-phone") || {}).value || "").trim();
    var consent = document.getElementById("anu-consent");
    if (!selectedDate || !selectedShip) {
      showError("Choose a green date and your ship.");
      return;
    }
    if (!name || !email || !phone) {
      showError("Add your name, email and phone.");
      return;
    }
    if (!consent || !consent.checked) {
      showError("Please agree to the booking conditions.");
      return;
    }
    var pay = document.getElementById("anu-pay");
    if (pay) {
      pay.disabled = true;
      pay.textContent = "Connecting to secure checkout…";
    }
    var payload = {
      productId: "the-antiguan-experience",
      bookingSessionId: window.crypto && crypto.randomUUID ? crypto.randomUUID() : "anu-" + Date.now(),
      guests: { adults: guests, children: 0, infants: 0 },
      customer: { name: name, email: email, phone: phone },
      cruise: {
        date: selectedDate,
        shipName: selectedShip,
        shipSlug: slug(selectedShip),
        cruiseLine: "",
        isCustomShip: false,
        scheduleMatched: true,
      },
      confirmationAcknowledged: true,
      clientDisplayedTotalCents: cents(guests),
    };
    fetch(API + "/api/bookings/checkout", {
      method: "POST",
      headers: { "content-type": "application/json", accept: "application/json" },
      body: JSON.stringify(payload),
    })
      .then(function (res) {
        return res.json().then(function (data) {
          return { ok: res.ok, data: data };
        });
      })
      .then(function (result) {
        var url = result.data && (result.data.checkoutUrl || result.data.url);
        if (!result.ok || !url) {
          showError((result.data && result.data.message) || "Checkout could not start. No payment was taken.");
          if (pay) {
            pay.disabled = false;
            pay.textContent = "Continue to booking";
          }
          return;
        }
        window.location.assign(url);
      })
      .catch(function () {
        showError("Network error starting checkout. No payment was taken.");
        if (pay) {
          pay.disabled = false;
          pay.textContent = "Continue to booking";
        }
      });
  });

  fetch("/data/antigua-experience-calls.json")
    .then(function (res) {
      return res.json();
    })
    .then(function (rows) {
      calls = rows;
      rows.forEach(function (row) {
        if (!byDate[row.date]) byDate[row.date] = [];
        if (byDate[row.date].indexOf(row.ship) === -1) byDate[row.date].push(row.ship);
      });
      var first = rows[0] ? rows[0].date.split("-").map(Number) : [2026, 12, 10];
      monthCursor = new Date(first[0], first[1] - 1, 1);
      readQuery();
      paint();
    })
    .catch(function () {
      root.textContent = "The cruise calendar could not be loaded. Please refresh the page.";
    });
})();
