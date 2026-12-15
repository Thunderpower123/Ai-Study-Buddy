import sys
import os

# Make sure all imports from the client root work when running tests from
# any directory. Adds the client/ folder to sys.path so pytest can find
# chatbot/, rag/, llm/, schemas/, utils/, etc.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
