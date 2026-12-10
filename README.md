# SmartPrint Kiosk

A full-stack web application built with Python and Flask to simulate a self-service document printing kiosk.

## Project Overview

SmartPrint Kiosk allows users to upload PDF documents, select printing settings, calculate the estimated cost, complete a simulated payment flow, and verify a passcode to complete a print job.

**Note:** This version is software-only. Payment and printing are simulated. Physical printer integration and a real payment gateway are not implemented.

## Features

- PDF document upload
- Print settings and price calculation
- Print job management using SQLite
- Simulated payment workflow
- Passcode generation and verification
- Print completion screen
- Session handling for kiosk workflow
- Automated tests using pytest

## Technologies Used

- Python
- Flask
- HTML
- CSS
- JavaScript
- SQLite
- pytest
- Git and GitHub

## Project Structure

```text
SmartPrintKiosk/
├── app.py
├── requirements.txt
├── templates/
├── static/
├── database/
├── tests/
│   └── test_kiosk_flow.py
└── README.md
```

*The actual folder structure may vary slightly depending on the project files.*

## Prerequisites

- Python installed
- Git (optional, for version control)

## Installation and Setup

1. Clone or download this repository.
2. Open a terminal in the project directory.
3. Create a virtual environment if you do not already have one:

   ```bash
   python -m venv .venv
   ```

4. Activate the environment on Windows PowerShell:

   ```powershell
   .\.venv\Scripts\Activate.ps1
   ```

5. Install dependencies:

   ```bash
   python -m pip install -r requirements.txt
   ```

## Run the Application

Start the Flask application:

```bash
python app.py
```

Open the following address in your browser:

```text
http://127.0.0.1:5000
```

## Run Tests

Run the automated kiosk flow tests:

```powershell
$env:PYTHONPATH = (Get-Location).Path
pytest .\tests\test_kiosk_flow.py -q
```

The test suite returned **16 passed** in the latest local run.

## Limitations

- Payment is simulated; no real payment gateway is connected.
- Print completion is simulated; no physical printer is connected.
- The application runs locally unless separately deployed to a server.

## Future Enhancements

- Integrate a compatible physical printer.
- Add a secure payment gateway.
- Connect a Raspberry Pi for kiosk hardware control.
- Improve monitoring and print-job status tracking.

## Author

**Allada Srujana**

## License

No license has been specified for this project yet.
