# Algerian Phone Number Parser 🇩🇿

A Python-based Algerian phone number parsing and validation tool. It identifies Algerian phone numbers and extracts useful information, including number type, carrier details, geographical location, and formatting.

The project provides both a Python interface and a command-line interface (CLI), with support for JSON output and standalone Windows executables.

## ✨ Features

- **Phone Number Validation:** Validate Algerian phone numbers.
- **Number Identification:** Identify mobile, landline, emergency, VoIP, VSAT, and IoT numbers.
- **Number Formatting:** Convert numbers into International, National, E.164, and RFC 3966 formats.
- **Carrier Detection:** Retrieve available carrier and network information.
- **Geographical Information:** Identify associated regions, wilaya codes, coordinates, altitude, and timezone when available.
- **Emergency Number Recognition:** Identify recognized emergency service numbers.
- **JSON Output:** Export phone number information in structured JSON format.
- **Interactive CLI:** Analyze multiple numbers through an interactive terminal.
- **Colorful Output:** Terminal output with automatic color detection and support for disabling colors.
- **Standalone Executable:** Build a Windows executable using PyInstaller.

## 📋 Requirements

- Python 3.8 or later
- Windows, Linux, or macOS

## 📦 Installation

Clone the repository:

```bash
git clone https://github.com/aymenbrahimdjelloul/algerian-phone-number-parser.git
```

Navigate to the project directory:

```bash
cd algerian-phone-number-parser
```

Install the required dependencies (if provided):

```bash
pip install -r requirements.txt
```

## 🚀 Usage

### Command-Line Interface

Analyze an Algerian phone number:

```bash
python algerian_phone_cli.py 0555123456
```

You can also use international formatting:

```bash
python algerian_phone_cli.py "+213 555 12 34 56"
```

### JSON Output

Export the results as JSON:

```bash
python algerian_phone_cli.py 0555123456 --json
```

### Disable Colors

```bash
python algerian_phone_cli.py 0555123456 --no-color
```

### Interactive Mode

Launch the interactive prompt:

```bash
python algerian_phone_cli.py
```

Enter a phone number and press Enter to analyze it.

Type `q`, `quit`, or `exit` to close the interactive session.

### Program Information

Display information about the application:

```bash
python algerian_phone_cli.py --about
```

Display the version:

```bash
python algerian_phone_cli.py --version
```

Display available arguments:

```bash
python algerian_phone_cli.py --help
```

## 🖥️ Building a Standalone Executable

You can package the CLI into a standalone executable using PyInstaller.

Install PyInstaller:

```bash
pip install pyinstaller
```

Build the executable:

```bash
pyinstaller --onefile --name algerian_phone algerian_phone_cli.py
```

The generated executable will be available in:

```text
dist/algerian_phone.exe
```

You can then run it directly without manually launching Python.

## 📁 Project Structure

```text
algerian-phone-number-parser/
│
├── algerian_phone_cli.py
├── __dz_phone_number.py
├── requirements.txt
├── README.md
└── LICENSE
```

*The project structure above is illustrative; adjust it to match the actual repository files.*

## 🛠️ Technologies

- **Python** – Core programming language.
- **argparse** – Command-line argument parsing.
- **JSON** – Structured data output.
- **ANSI Escape Codes** – Terminal styling and colors.
- **PyInstaller** – Standalone executable generation.

## ⚠️ Disclaimer

The accuracy and availability of carrier, geographical, and network information depend on the underlying metadata.

This project is intended for educational, development, and informational purposes. It does not provide real-time subscriber identification, private subscriber information, or guaranteed network ownership information.

## 👨‍💻 Author

**Aymen Brahim Djelloul**

- GitHub: [@aymenbrahimdjelloul](https://github.com/aymenbrahimdjelloul)

## 📄 License

This project is distributed under the MIT License.

See the [LICENSE](LICENSE) file for details.

---

<p align="center">
  <b>Made with Python 🇩🇿</b><br>
  Algerian Phone Number Parser
</p>
