# Part 3 - Online Restaurant Ordering System

## Start the demo

On Windows with MySQL Server and the Python dependencies installed, run `powershell -ExecutionPolicy Bypass -File .\Start-Demo.ps1` from the repo root. This starts a private localhost MySQL instance, loads the examples on first launch and starts Swagger. Press Enter in that window when the demo is done.

## Submission files

- [Sprint backlog](Team18_Sprint_Backlog.xlsx) and reviews for [Sprint 1](Team18_Sprint_1_Review.docx) and [Sprint 2](Team18_Sprint_2_Review.docx)
- [Updated product backlog](Team18_Product_Backlog.xlsx) and [user stories](Team18_User_Stories.xlsx)
- [User manual](Team18_OROS_User_Manual.pdf) and [technical document](Team18_OROS_Technical_Document.pdf)

## Manual setup

Use a fresh MySQL schema. Set `OROS_DB_NAME`, `OROS_DB_USER`, and `OROS_DB_PASSWORD` for your local installation. Optional overrides are `OROS_DB_HOST` and `OROS_DB_PORT`. Install with `python -m pip install -r requirements.txt`, start with `uvicorn api.main:app`, then open [Swagger](http://127.0.0.1:8000/docs).

Run `python part-3/seed_demo.py` once against an empty demo schema. It prints IDs and tracking numbers and creates takeout and delivery orders, menu items, inventory, payments, a promotion, and a review. Run `python -m pytest -q` from the repo root for the sample and workflow checks. Reports take UTC calendar dates.

## Two-sprint task and endpoint map

Story numbers below match the team's Part 1 submission. The split groups the work by dependency. Confirm actual sprint dates and task ownership from your meeting records before submission.

| Sprint | Task | Story | Endpoint or evidence |
| --- | --- | --- | --- |
| 1 | S1-01 Maintain menu and show nutrition and prices | 2, 3 | CRUD `/menu/`, `/menu/{id}` |
| 1 | S1-02 Find dishes by food type | 3 | GET `/menu/search?category=vegetarian` |
| 1 | S1-03 Maintain stock and recipes | 2 | CRUD `/ingredients/` and `/recipes/` |
| 1 | S1-04 Capture a guest's cart and contact details | 1 | POST `/checkout/`, CRUD `/customers/` |
| 1 | S1-05 Choose fulfillment and validate delivery addresses | 4 | POST `/checkout/` |
| 1 | S1-06 Check combined recipe demand and reserve inventory | 1, 4 | POST `/checkout/` returns 409 with ingredient shortages |
| 1 | S1-07 List, inspect and update orders | 5, 8 | GET `/staff/orders/`, GET `/staff/orders/{id}`, PATCH `/staff/orders/{id}/status`; CRUD `/orders/` and `/orderdetails/` |
| 2 | S2-01 Return guest tracking status | 7, 8 | GET `/tracking/{tracking_number}` |
| 2 | S2-02 Record card and cash payments and manage their status | 6 | CRUD `/payments/` |
| 2 | S2-03 Manage expiring promo codes and calculate checkout discounts | 10 | CRUD `/promotions/`, POST `/checkout/` |
| 2 | S2-04 Capture verified dish reviews and show public feedback | 9 | CRUD `/reviews/`, GET `/menu/{id}/reviews` |
| 2 | S2-05 Report low sales and complaints | 11 | GET `/reports/dishes` |
| 2 | S2-06 Report daily paid revenue and filter orders by date | 5, 11 | GET `/reports/revenue?day=YYYY-MM-DD`, GET `/staff/orders/?start=YYYY-MM-DD&end=YYYY-MM-DD` |
| 2 | S2-07 Verify workflows and document the demo | 12 | Swagger, seed script and pytest |

The earlier location finder story (13) remains deferred. Inventory and payments use the existing Part 2 MySQL tables. Card payment is simulated for the course demo and collects no card number or CVV. Cash starts pending and can be marked paid. Use the app locally with synthetic data for the presentation. Staff routes have no login in this classroom build.

## Recording outline

- **0:00-0:40:** Everyone on camera. Introduce the restaurant ordering problem, the team and the nine-table MySQL model.
- **0:40-2:25:** Search vegetarian dishes in Swagger. Place a guest delivery order with `DEMO10`, show the tracking number, and record a simulated payment. Update the order as staff and fetch the new tracking status.
- **2:25-3:45:** Show daily revenue and date filtering. Try a Garden Wrap quantity above remaining stock to show the 409 details. Show the complaint in the dish report and public reviews.
- **3:45-4:35:** Explain reserving a shared ingredient consistently, calculating totals on the server and validating reviews against purchased dishes. Show the pytest result and wrap up.

Record with all group members on camera, then upload the finished recording to the repo. Add the recording link here for the submission.
Martha did not have a working webcam at the time of recording.

Demo Recording: https://drive.google.com/file/d/1s8rNQh4-phGV2yfG1cQsnIiAiStKyHnY/view?usp=drive_link

