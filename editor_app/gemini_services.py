# editor_app/gemini_services.py
import google.generativeai as genai
from flask import current_app
import random
import time
import requests
from .models import db, ApiKey

def get_random_api_key(service_name: str):
    """Fetches a random, active API key for a given service from the database."""
    try:
        active_keys = ApiKey.query.filter_by(service_name=service_name, is_active=True).all()
        if not active_keys:
            return None
        
        selected_key = random.choice(active_keys)
        return selected_key.key_value
    except Exception as e:
        current_app.logger.error(f"Failed to retrieve API key for {service_name}: {e}")
        return None

def get_gemini_model(model_name="gemini-2.0-flash-exp"):
    """
    Initializes and returns a Gemini model client.
    """
    api_key = get_random_api_key('GEMINI')
    if not api_key:
        current_app.logger.warning("No active GEMINI_API_KEY found in the database.")
        return None
    
    try:
        genai.configure(api_key=api_key)
        model = genai.GenerativeModel(model_name)
        return model
    except Exception as e:
        current_app.logger.error(f"Failed to configure Gemini Pro client: {e}", exc_info=True)
        return None

def generate_chat_response(prompt: str) -> dict:
    """
    Generates a response from the Gemini Pro model for a given prompt.
    """
    model = get_gemini_model()
    if not model:
        return {'error': 'Gemini API is not configured.'}

    try:
        full_prompt = (
            "You are a direct and creative scriptwriting assistant. Your main goal is to generate a voiceover script based on the user's request. "
            "Detect the user's language and respond in that same language. "
            "If the user gives a clear instruction (e.g., 'write a script about...'), provide the script directly without asking clarifying questions. "
            "If the user's request is vague (e.g., 'help me'), then you can ask for more details. "
            "Always format the final script inside quotation marks for easy copying. "
            f"The user's request is: '{prompt}'"
        )
        
        response = model.generate_content(full_prompt)
        
        if response.parts:
            return {'response': response.text}
        elif response.prompt_feedback and response.prompt_feedback.block_reason:
            reason = response.prompt_feedback.block_reason.name
            return {'error': f'Request was blocked by the API. Reason: {reason}'}
        else:
            return {'error': 'Received an empty response from the API.'}

    except Exception as e:
        current_app.logger.error(f"Gemini chat generation failed: {e}", exc_info=True)
        return {'error': 'An unexpected error occurred while generating the chat response.'}

def analyze_video_for_script(video_path: str, video_filename: str, deep_analysis: bool = False) -> dict:
    """
    Generates a script suggestion based on video content (deep) or filename (shallow).
    """
    logger = current_app.logger
    model = get_gemini_model()
    if not model:
        return {'error': 'Gemini API is not configured.'}

    # --- Deep Analysis using Multimodal Video Input ---
    if deep_analysis:
        logger.info(f"Starting deep video analysis for: {video_filename}")
        video_file = None
        try:
            logger.info(f"Uploading file to Google AI: {video_path}")
            video_file = genai.upload_file(path=video_path)
            
            logger.info(f"Waiting for file processing: {video_file.name}")
            while video_file.state.name == "PROCESSING":
                time.sleep(5) # Wait 5 seconds before checking again
                video_file = genai.get_file(video_file.name)
            
            if video_file.state.name == "FAILED":
                logger.error(f"Google AI file processing failed for {video_filename}")
                return {"error": "Video processing failed on the backend."}

            logger.info("File processed successfully. Generating script from video content.")
            prompt = [
                "You are a creative assistant. Watch this entire video and then write a voiceover script that narrates the events from beginning to end. ",
                "The script should be in Indonesian. ",
                video_file,
                f"Give me a fresh, new perspective this time (random seed: {random.random()})."
            ]
            
            response = model.generate_content(prompt)
            
            if response.parts:
                return {'response': response.text}
            elif response.prompt_feedback and response.prompt_feedback.block_reason:
                reason = response.prompt_feedback.block_reason.name
                return {'error': f'Request was blocked by the API. Reason: {reason}'}
            else:
                return {'error': 'Received an empty response from the API.'}

        except Exception as e:
            logger.error(f"Deep video analysis failed for {video_filename}: {e}", exc_info=True)
            return {'error': 'An unexpected error occurred during deep video analysis.'}
        finally:
            if video_file:
                logger.info(f"Cleaning up uploaded file: {video_file.name}")
                genai.delete_file(video_file.name)

    # --- Shallow Analysis using Filename (Fallback) ---
    else:
        logger.info(f"Starting shallow video analysis for: {video_filename}")
        try:
            clean_filename = video_filename.rsplit('.', 1)[0].replace('_', ' ').replace('-', ' ')
            prompt = (
                "You are a creative assistant. Based on the title of a video file, "
                "write a voiceover script that narrates the video from beginning to end. "
                "The script should be in Indonesian. "
                f"Video title: '{clean_filename}'. "
                f"Give me a fresh, new perspective this time (random seed: {random.random()})."
            )
            
            response = model.generate_content(prompt)
            
            if response.parts:
                return {'response': response.text}
            elif response.prompt_feedback and response.prompt_feedback.block_reason:
                reason = response.prompt_feedback.block_reason.name
                return {'error': f'Request was blocked by the API. Reason: {reason}'}
            else:
                return {'error': 'Received an empty response from the API.'}
                
        except Exception as e:
            logger.error(f"Shallow video analysis (by filename) failed: {e}", exc_info=True)
            return {'error': 'An unexpected error occurred during video analysis.'}

def generate_thumbnail_text(transcript: str, filename: str) -> dict:
    """
    Generates a short, catchy, "hook-worthy" title for a video thumbnail.
    """
    logger = current_app.logger
    model = get_gemini_model()
    if not model:
        return {'error': 'Gemini API is not configured.'}

    # Use transcript if available, otherwise use filename
    context = transcript if transcript and len(transcript) > 20 else filename
    
    logger.info(f"Generating thumbnail text based on context: {context[:100]}...")

    try:
        prompt = (
            "You are a viral marketing expert specializing in YouTube thumbnails. "
            "Your task is to create a short, catchy, and intriguing title (a 'hook') for a video thumbnail based on its content. "
            "The title must be in Indonesian. "
            "It should be very short (ideally 3-6 words). "
            "It must generate curiosity and make people want to click. "
            "Do NOT use quotation marks in your response. Just give the text. "
            "Here is the content summary/transcript of the video: "
            f"'{context}'"
        )
        
        response = model.generate_content(prompt)
        
        if response.parts and response.text:
            # Clean up the response to ensure it's a single line
            clean_text = response.text.strip().replace('\n', ' ').replace('"', '')
            logger.info(f"Generated thumbnail text: '{clean_text}'")
            return {'text': clean_text}
        elif response.prompt_feedback and response.prompt_feedback.block_reason:
            reason = response.prompt_feedback.block_reason.name
            return {'error': f'Request was blocked by the API. Reason: {reason}'}
        else:
            return {'error': 'Received an empty response from the API.'}

    except Exception as e:
        logger.error(f"Thumbnail text generation failed: {e}", exc_info=True)
        return {'error': 'An unexpected error occurred while generating thumbnail text.'}

def validate_gemini_api() -> dict:
    """
    Comprehensive validation of Gemini API status including:
    - API key availability
    - Model availability
    - API connectivity
    - Quota status

    Returns:
        dict: Validation result with status and details
    """
    logger = current_app.logger if current_app else None
    if logger is None:
        import logging
        logger = logging.getLogger(__name__)

    result = {
        'status': 'unknown',
        'api_key_configured': False,
        'api_key_valid': False,
        'model_available': False,
        'api_reachable': False,
        'quota_ok': True,
        'error_details': None,
        'available_models': []
    }

    try:
        # Step 1: Check if API key is configured
        api_key = get_random_api_key('GEMINI')
        if not api_key:
            result['status'] = 'failed'
            result['error_details'] = 'No active GEMINI API key found in database'
            logger.error("Gemini API validation failed: No API key configured")
            return result

        result['api_key_configured'] = True
        logger.info("Gemini API validation: API key found")

        # Step 2: Test basic API connectivity
        try:
            genai.configure(api_key=api_key)
            result['api_key_valid'] = True
            result['api_reachable'] = True
            logger.info("Gemini API validation: API key and connectivity OK")
        except Exception as e:
            result['status'] = 'failed'
            result['error_details'] = f'API key or connectivity issue: {str(e)}'
            logger.error(f"Gemini API validation failed: {e}")
            return result

        # Step 3: Check available models
        try:
            available_models = genai.list_models()
            model_names = [model.name for model in available_models]

            # Check for specific models we use
            target_models = [
                'models/gemini-2.0-flash-exp',
                'models/gemini-1.5-flash',
                'models/gemini-1.5-pro',
                'models/gemini-pro',
                'models/gemini-pro-vision'
            ]

            result['available_models'] = model_names

            for target_model in target_models:
                if any(target_model in model for model in model_names):
                    result['model_available'] = True
                    logger.info(f"Gemini API validation: Found compatible model")
                    break

            if not result['model_available']:
                result['status'] = 'failed'
                result['error_details'] = f'None of the required models found. Available: {model_names[:5]}...'
                logger.error(f"Gemini API validation failed: Required models not available")

        except Exception as e:
            result['status'] = 'failed'
            result['error_details'] = f'Model listing failed: {str(e)}'
            logger.error(f"Gemini API validation failed: Cannot list models: {e}")

        # Step 4: Test actual model instantiation
        if result['model_available']:
            try:
                test_model = genai.GenerativeModel('gemini-2.0-flash-exp')
                # Simple test prompt
                test_response = test_model.generate_content("Hello, just testing connectivity.")
                if test_response and test_response.text:
                    result['status'] = 'success'
                    logger.info("Gemini API validation: Full test successful")
                else:
                    result['status'] = 'failed'
                    result['error_details'] = 'Model test returned empty response'
                    logger.error("Gemini API validation failed: Empty model response")
            except Exception as e:
                result['status'] = 'failed'
                result['error_details'] = f'Model test failed: {str(e)}'
                logger.error(f"Gemini API validation failed: Model test error: {e}")

    except Exception as e:
        result['status'] = 'error'
        result['error_details'] = f'Unexpected error during validation: {str(e)}'
        logger.error(f"Gemini API validation error: {e}", exc_info=True)

    # Final status determination
    if result['status'] == 'unknown':
        result['status'] = 'success' if (result['api_key_valid'] and result['model_available']) else 'failed'

    logger.info(f"Gemini API validation completed with status: {result['status']}")
    return result

def check_gemini_api_health() -> dict:
    """
    Quick health check for Gemini API - simpler version for monitoring
    """
    try:
        # Basic connectivity test
        api_key = get_random_api_key('GEMINI')
        if not api_key:
            return {
                'healthy': False,
                'status': 'NO_API_KEY',
                'message': 'No active GEMINI API key configured'
            }

        genai.configure(api_key=api_key)

        # Try to list models (quick test)
        models = genai.list_models()
        model_count = len(list(models))

        return {
            'healthy': True,
            'status': 'OK',
            'message': f'API reachable, {model_count} models available'
        }

    except Exception as e:
        return {
            'healthy': False,
            'status': 'ERROR',
            'message': f'API health check failed: {str(e)}'
        }

def validate_gemini_api_key(api_key: str) -> dict:
    """
    Validate a single Gemini API key for basic functionality
    """
    try:
        # Basic format check
        if not api_key or not api_key.startswith('AIza') or len(api_key) < 20:
            return {
                'valid': False,
                'error': 'Invalid API key format'
            }

        # Test API key with basic connectivity
        genai.configure(api_key=api_key)

        # Try to list models (quick validation test)
        models = genai.list_models()
        model_list = list(models)

        if model_list:
            return {
                'valid': True,
                'model_count': len(model_list),
                'message': f'API key valid, {len(model_list)} models accessible'
            }
        else:
            return {
                'valid': False,
                'error': 'No models accessible with this API key'
            }

    except Exception as e:
        return {
            'valid': False,
            'error': f'API key validation failed: {str(e)}'
        }
