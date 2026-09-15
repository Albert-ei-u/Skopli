import json
from app.agent.core import process_cycle
from app.state import load_state

def main():
    print("--- Starting skopli Agent Cycle ---")
    actions = process_cycle()
    
    if not actions:
        print("No new emails to process.")
    else:
        print(f"Processed {len(actions)} emails.")
        for act in actions:
            print(f"\n[Email] {act['subject']}")
            print(f"  -> {act['action']}")
            
    print("\n--- Final State Summary ---")
    state = load_state()
    print(f"Open Escalations: {len([e for e in state['escalations'] if not e['resolved']])}")
    print(f"Drafts Created: {len(state['drafts'])}")
    print(f"Deliverables Logged: {len(state['deliverables'])}")
    
if __name__ == "__main__":
    main()
