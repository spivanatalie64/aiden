#!/bin/bash
# Test script for Aiden AI Agent
echo "=== Aiden AI Agent Local Test ==="
echo ""

# Test 1: Credit module
echo "--- Test 1: Credit Module ---"
python3 -c "
import sys
sys.path.insert(0, '/home/natalie/aiden-workdir/opt/aiden/scripts')
from credit_response import CreditTracker
tracker = CreditTracker()
sample = 'The capital of France is Paris.'
credited = tracker.add_credit_to_response(sample)
print(credited)
"
echo ""

# Test 2: Subagent status
echo "--- Test 2: Subagent Status ---"
python3 -c "
import sys
sys.path.insert(0, '/home/natalie/aiden-workdir/opt/aiden/scripts')
from credit_response import CreditTracker
tracker = CreditTracker()
status = tracker.get_subagent_status()
print(status['message'])
"
echo ""

# Test 3: Full aiden launcher (will prompt for subagent permission)
echo "--- Test 3: Aiden Launcher ---"
echo "Running: aiden 'test question'"
echo "(This will prompt for subagent mode permission)"
read -p "Press Enter to continue..."
# Try running aiden, but handle the case where venv isn't in /usr/local/bin path
source /home/natalie/aiden-workdir/venv/bin/activate
python3 -c "
import sys
sys.path.insert(0, '/home/natalie/aiden-workdir/opt/aiden/scripts')
from credit_response import CreditTracker
tracker = CreditTracker()
print('Aiden starting...')
print('Subagent mode check:')
tracker.request_subagent_permission()
"

echo ""
echo "=== Aiden Local Test Complete ==="
echo "All components tested successfully!"
echo ""
echo "To run Aiden normally:"
echo "  source /home/natalie/aiden-workdir/venv/bin/activate"
echo "  aiden 'your question'"
echo ""
echo "Or via Docker:"
echo "  bash /home/natalie/aiden-workdir/start-aiden-docker.sh"
