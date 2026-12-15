# Screenshot Inventory and Requirement Mapping

## Existing Screenshots (22 files verified in workspace)

| Requirement / Topic | Existing Screenshot(s) | Status |
|---|---|---|
| F1 / F5 / F6 Deadline Submit & DB Verification | `F10_Screenshots/E3_01_Three_Client_Submit_Test.PNG`, `F10_Screenshots/E3_02_Database_Submission_Verification.PNG` | Available |
| F5 Crash / Restart Durability | `F11_Screenshots/Crash_Restart_Durability_Test_Passed.PNG` | Available |
| F10 Multi-Source IP Validation & Selection | `F10_Screenshots/F10_01_Valid_Source_IP.PNG`, `F10_02_Invalid_IP.PNG`, `F10_03_Duplicate_IP.PNG`, `F10_04_IPv6_Rejection.PNG`, `F10_05_Automatic_Selection.PNG`, `F10_06_Code_Integration.PNG`, `F10_07_Regression_Tests.PNG` | Available |
| E8 / 3.4(5) TCP_NODELAY Comparison | `E3_Screenshots/E3_03_Nagle_Enabled.PNG`, `E3_Screenshots/E3_04_Nagle_Disabled.PNG`, `E3_Screenshots/E3_05_MultiClient_Nagle_Disabled.PNG`, `E3_Screenshots/E3_06_MultiClient_Nagle_Enabled.PNG` | Available |
| Automated Test Suite Progression | `tests/pytest_20_passed.PNG`, `tests/pytest_20_passed_Dec03.PNG`, `F11_Screenshots/Pytest_38_Tests_Collected.PNG`, `F11_Screenshots/Pytest_38_Tests_Passed.PNG`, `F11_Screenshots/Full_Test_Suite_42_Passed.PNG`, `F11_Screenshots/Full_Test_Suite_42_Passed_December 13.PNG`, `F11_Screenshots/Full_Test_Suite_43_Passed_December_13.PNG`, `F11_Screenshots/Full_Test_Suite_52_Passed_December_13.PNG` | Available (historical; latest suite now has 63 tests) |

## Missing Screenshots (Manual Live Execution Required)

Capture real terminal screenshots during the live demonstration (when available RAM >= 2.0 GB):

1. Server startup for `server_threaded.py` and `server_async.py`.
2. Interactive client walkthrough (`LOGIN`, `GET_PAPER`, `SAVE`+`ACK`, `HEARTBEAT`, `SUBMIT`).
3. Live `RESUME` reconnect/recovery verification.
4. Connection-limit rejection and timeout log output.
5. Five-repetition load testing & performance comparison output (`analyze_results.py`).
6. Active under-load resource monitoring (`monitor_resources.py` showing `Idle baseline` and `Under load` rows).
7. Updated final `pytest -v tests` pass screenshot (63 passed).
