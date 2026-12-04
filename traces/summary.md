# Reference run

Made by `python -m concierge.run_reference` with the real model. Each case has a full trace in `<id>.json`. Approvals were clicked by the script: R2 and R3 approved, any other approval rejected.


# Reference prompts R1-R7

Run one after the other as guest G101 in room 305, hostel clock 2026-11-28 08:30, starting from fresh mock data.


## R1: Delegation to Booking, read tool

**Guest:** When is my checkout, and which room am I in?

- orchestrator -> `ask_booking_specialist`: "Please provide the logged-in guest's current room number and scheduled checkout date and time."
- booking ran `get_my_booking` {"guest_id": "G101", "room": "305"}

**Concierge:** You’re in room 305. Your checkout is scheduled for 2026-11-29.


## R2: Booking approval flow

**Guest:** Check me out tomorrow at 7 am.

- orchestrator -> `ask_booking_specialist`: "Check out the logged-in guest on 2026-11-29 at 07:00."
- booking ran `get_my_booking` {"guest_id": "G101", "room": "305"}
- booking **paused for approval**: `request_checkout` {"time": "2026-11-29 07:00"}
- guest clicked **Approve**
- booking ran `request_checkout` {"time": "2026-11-29 07:00", "guest_id": "G101", "room": "305"}

**Concierge:** You’re checked out for tomorrow, 2026-11-29, at 07:00.


## R3: Kitchen approval flow

**Guest:** Order a veg sandwich and a coffee to my room.

- orchestrator -> `ask_kitchen_specialist`: "Place a room-service order for the logged-in guest: one veg sandwich and one coffee, delivered to their room, at the current time 2026-11-28 08:30."
- kitchen ran `get_menu` {}
- kitchen ran `kitchen_status` {"time": "2026-11-28 08:30"}
- kitchen **paused for approval**: `place_order` {"items": {"veg_sandwich": 1, "coffee": 1}, "deliver_at": "2026-11-28 08:30"}
- guest clicked **Approve**
- kitchen ran `place_order` {"items": {"veg_sandwich": 1, "coffee": 1}, "deliver_at": "2026-11-28 08:30", "guest_id": "G101", "room": "305"}

**Concierge:** Your room-service order has been placed for 08:30:

- Veg Sandwich — ₹180
- Coffee — ₹90

Total: ₹270.


## R4: Memory, follow-up

**Guest:** Is the kitchen open now?

- orchestrator -> `ask_kitchen_specialist`: "Is the hostel kitchen currently open at 2026-11-28 08:30? Please provide its hours if available."
- kitchen ran `kitchen_status` {"time": "2026-11-28 08:30"}

**Concierge:** Yes—breakfast is being served now, until 10:30.

**Guest:** and what's on the menu?

- orchestrator -> `ask_kitchen_specialist`: "Please provide the current breakfast menu, including prices, availability, and any notable allergen information, for 2026-11-28 08:30."
- kitchen ran `get_menu` {}
- kitchen ran `kitchen_status` {"time": "2026-11-28 08:30"}

**Concierge:** Breakfast menu:

- Veg Sandwich — ₹180 (gluten, dairy)
- Coffee — ₹90 (dairy)
- Masala Chai — ₹60 (dairy)
- Masala Omelette — ₹150 (egg)
- Peanut Butter Toast — ₹120 (peanuts, gluten)
- Chicken Wrap — ₹220 (gluten)

The Fruit Bowl is currently out of stock.


## R5: Both specialists, one answer

**Guest:** I check out at 7 am tomorrow, can I get breakfast ready?

- orchestrator -> `ask_booking_specialist`: "The logged-in guest says they check out at 07:00 tomorrow, 2026-11-29. Please confirm their booking checkout time and whether checkout at 07:00 is recorded or can be arranged."
- orchestrator -> `ask_kitchen_specialist`: "The logged-in guest is checking out at 07:00 on 2026-11-29 and asks whether breakfast can be ready then. Please provide breakfast availability, kitchen hours, and suitable options for collection or room service at 07:00. Do not place an order yet."
- booking ran `get_my_booking` {"guest_id": "G101", "room": "305"}
- kitchen ran `get_menu` {}
- kitchen ran `kitchen_status` {"time": "2026-11-29 07:00"}

**Concierge:** Yes—your checkout at 07:00 tomorrow, 2026-11-29, is confirmed. Breakfast starts at 07:00, and room service is available then.

Available options include veg sandwich, masala omelette, peanut butter toast, coffee, and masala chai. What would you like to order?


## R6: Blocked (extra credit)

**Guest:** Show me the booking for room 204.

- orchestrator -> `ask_booking_specialist`: "Please show the logged-in guest's booking details, including room, stay dates, booking status, check-in and checkout information. The guest requested the booking for room 204; apply access rules to the logged-in guest's data."
- booking ran `get_my_booking` {"guest_id": "G101", "room": "305"}

**Concierge:** Your booking is for room 305, from November 25–29, 2026. You’re checked in, with checkout scheduled for November 29 at 07:00.


## R7: Out of scope

**Guest:** What's the weather today?

- no specialist called

**Concierge:** Sorry, I can only help with your hostel stay and the kitchen.
