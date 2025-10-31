#!/usr/bin/env python3
"""
Safe Python Script Execution Service
A Flask application that safely executes Python scripts using nsjail for sandboxing.
"""

import os
import re
import subprocess
import tempfile
import json
import logging
from flask import Flask, request, jsonify
from werkzeug.utils import secure_filename
import traceback

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024  # 16MB max request size

# Allowed file extensions
ALLOWED_EXTENSIONS = {'py'}

def allowed_file(filename):
    """Check if the uploaded file has an allowed extension."""
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

def validate_python_code(code):
    """
    Basic validation of Python code to prevent obvious security issues.
    Allows basic libraries like os, pandas, numpy; blocks clearly dangerous builtins and networking.
    """
    dangerous_patterns = [
        r'import\s+subprocess',
        r'from\s+subprocess\s+import',
        r'__import__\s*\(',
        r'eval\s*\(',
        r'exec\s*\(',
        r'compile\s*\(',
        r'open\s*\(',
        r'input\s*\(',
        r'raw_input\s*\(',
        r'execfile\s*\(',
        r'import\s+socket',
        r'from\s+socket\s+import',
        r'import\s+ftplib',
        r'from\s+ftplib\s+import',
        r'import\s+http',
        r'from\s+http\s+import',
        r'import\s+urllib',
        r'from\s+urllib\s+import',
    ]

    for pattern in dangerous_patterns:
        if re.search(pattern, code, re.MULTILINE | re.IGNORECASE):
            raise ValueError(f"Potentially dangerous code detected: {pattern}")

    # Require a main function definition to exist syntactically
    if not re.search(r'\n?def\s+main\s*\(', code):
        raise ValueError("No main() function found in the provided script")

    return True

def extract_main_function(code):
    """
    Extract the main function from Python code using regex.
    """
    # Pattern to match main function definition and its body
    main_pattern = r'def\s+main\s*\([^)]*\)\s*:\s*\n((?:\s{4}.*\n)*)'
    
    match = re.search(main_pattern, code, re.MULTILINE)
    if not match:
        raise ValueError("No main function found in the provided code")
    
    main_body = match.group(1)
    
    # Clean up the indentation (remove leading 4 spaces from each line)
    lines = main_body.strip().split('\n')
    cleaned_lines = []
    
    for line in lines:
        if line.strip():  # Skip empty lines
            if line.startswith('    '):
                cleaned_lines.append(line[4:])  # Remove 4 spaces
            else:
                cleaned_lines.append(line)
    
    return '\n'.join(cleaned_lines)

def build_nsjail_cmd(workdir):
    """
    Build nsjail command-line with safe defaults and necessary mounts.
    """
    cmd = [
        'nsjail',
        '--mode', 'o',                # one-shot
        '--time_limit', '10',         # seconds
        '--max_cpus', '1',
        '--iface_no_lo',              # no network
        '--disable_proc',
        '--disable_clone_newuser',    # Disable user namespace for Docker compatibility
        '--disable_rlimits',          # Disable rlimits for Docker compatibility
        '--rlimit_cpu', '5',
        '--cwd', '/work',
        '--env', 'LD_LIBRARY_PATH=/usr/local/lib:/usr/lib:/lib',
        '--env', 'PYTHONUNBUFFERED=1',
        '--env', 'HOME=/work',
        '--env', 'MPLCONFIGDIR=/work',
    ]

    # Bind common runtime paths if they exist in the container
    for ro_path in ['/usr', '/bin', '/lib', '/usr/local', '/usr/local/lib']:
        if os.path.exists(ro_path):
            cmd += ['--bindmount_ro', ro_path]

    cmd += ['--bindmount', f'{workdir}:/work']
    cmd += ['--', '/usr/local/bin/python3', '/work/runner.py']
    return cmd

def execute_with_nsjail(script_text):
    """
    Execute user script safely with nsjail using a harness that calls main().
    Returns dict with stdout, stderr, return_code, result (if any).
    """
    workdir = tempfile.mkdtemp(prefix='exec_')
    user_script_path = os.path.join(workdir, 'user_script.py')
    runner_path = os.path.join(workdir, 'runner.py')
    result_path = os.path.join(workdir, 'result.json')

    # Write user script
    with open(user_script_path, 'w', encoding='utf-8') as f:
        f.write(script_text)

    # Write runner harness
    runner_code = f"""
import json, sys
import runpy

globals_dict = runpy.run_path('user_script.py')
if 'main' not in globals_dict or not callable(globals_dict['main']):
    print('No main() function found', file=sys.stderr)
    sys.exit(2)

try:
    ret = globals_dict['main']()
    with open('result.json', 'w', encoding='utf-8') as rf:
        json.dump(ret, rf)
except TypeError as e:
    print(f'Non-JSON-serializable return: {{e}}', file=sys.stderr)
    sys.exit(3)
"""
    with open(runner_path, 'w', encoding='utf-8') as f:
        f.write(runner_code)

    cmd = build_nsjail_cmd(workdir)

    env = os.environ.copy()

    process = subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        env=env
    )

    try:
        stdout, stderr = process.communicate(timeout=20)
    except subprocess.TimeoutExpired:
        process.kill()
        stdout, stderr = process.communicate()
        return {'stdout': stdout, 'stderr': 'Execution timeout exceeded', 'return_code': -1}
    finally:
        pass

    result_value = None
    if process.returncode == 0 and os.path.exists(result_path):
        try:
            with open(result_path, 'r', encoding='utf-8') as rf:
                result_value = json.load(rf)
        except Exception as e:
            stderr = (stderr or '') + f"\nFailed to read result: {e}"

    # Cleanup workspace
    try:
        for fn in (user_script_path, runner_path, result_path):
            if os.path.exists(fn):
                os.unlink(fn)
        os.rmdir(workdir)
    except Exception:
        pass

    return {
        'stdout': stdout,
        'stderr': stderr,
        'return_code': process.returncode,
        'result': result_value,
    }

@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint."""
    return jsonify({'status': 'healthy', 'service': 'python-executor'})

@app.route('/execute', methods=['POST'])
def execute_script():
    """
    Execute a Python script safely.
    Expects JSON body: {"script": "def main(): ..."}
    Returns: {"result": <main() return>, "stdout": <script stdout>}
    """
    try:
        if not request.is_json:
            return jsonify({'error': 'Content-Type must be application/json'}), 400

        payload = request.get_json(silent=True)
        if not payload or 'script' not in payload:
            return jsonify({'error': "Missing 'script' in JSON body"}), 400

        code = payload['script']
        if not isinstance(code, str):
            return jsonify({'error': "'script' must be a string"}), 400

        if len(code) == 0 or len(code) > 200_000:
            return jsonify({'error': 'Invalid script length'}), 400

        try:
            validate_python_code(code)
        except ValueError as e:
            return jsonify({'error': f'Code validation failed: {str(e)}'}), 400

        exec_result = execute_with_nsjail(code)

        if exec_result.get('result') is None and exec_result.get('return_code') == 0:
            return jsonify({'error': 'main() did not return a JSON-serializable value', 'stdout': exec_result.get('stdout', '')}), 400

        if exec_result.get('return_code') != 0:
            return jsonify({'error': exec_result.get('stderr') or 'Execution failed', 'stdout': exec_result.get('stdout', '')}), 400

        return jsonify({'result': exec_result.get('result'), 'stdout': exec_result.get('stdout', '')})

    except Exception as e:
        logger.error(f"Unexpected error: {str(e)}")
        logger.error(traceback.format_exc())
        return jsonify({'error': 'Internal server error'}), 500

@app.route('/', methods=['GET'])
def index():
    """API documentation endpoint."""
    return jsonify({
        'service': 'Safe Python Script Execution Service',
        'version': '1.0.0',
        'endpoints': {
            'POST /execute': 'Execute a Python script with main() function',
            'GET /health': 'Health check',
            'GET /': 'This documentation'
        },
        'usage': {
            'description': 'POST JSON with a Python script containing a main() function',
            'example': 'curl -X POST -H "Content-Type: application/json" -d "{\\"script\\": \\\"def main():\\n    return {\\\\\\"ok\\\\\\": True}\\\"}" https://your-service-url/execute'
        }
    })

if __name__ == '__main__':
    # Check if nsjail is available
    try:
        subprocess.run(['nsjail', '--version'], capture_output=True, check=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        logger.warning("nsjail not found. Running without sandboxing (NOT RECOMMENDED FOR PRODUCTION)")
    
    app.run(host='0.0.0.0', port=8080, debug=False)
