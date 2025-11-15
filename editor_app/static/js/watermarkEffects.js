/**
 * Watermark Effects Module
 * Handles various animation effects for watermarks in the video editor
 */

// Configuration for animation effects
const EFFECT_CONFIG = {
    running_h: {
        name: 'Running Horizontal',
        previewClass: 'wm-running-h'
    },
    running_v: {
        name: 'Running Vertical',
        previewClass: 'wm-running-v'
    },
    random_move: {
        name: 'Random Movement',
        previewClass: 'wm-random-move'
    },
    bounce: {
        name: 'Bounce',
        previewClass: 'wm-bounce'
    },
    fade: {
        name: 'Fade',
        previewClass: 'wm-fade'
    },
    static: {
        name: 'Static',
        previewClass: 'wm-static'
    }
};

// Store animation intervals to clear them when needed
let activeAnimations = {
    textInterval: null,
    imageInterval: null
};

// Preview container elements
let textPreviewContainer = null;
let imagePreviewContainer = null;

/**
 * Initialize watermark effects functionality
 */
export function initializeWatermarkEffects() {
    console.log('Initializing watermark effects...');
    
    // Add CSS for watermark effect previews
    addWatermarkEffectStyles();
    
    // Create preview containers
    createPreviewContainers();
    
    // Set up event listeners
    setupEventListeners();
}

/**
 * Add CSS styles for watermark effect previews
 */
function addWatermarkEffectStyles() {
    const styleElement = document.createElement('style');
    styleElement.textContent = `
        /* Watermark preview containers */
        .watermark-preview-container {
            position: relative;
            height: 100px;
            border: 1px dashed #ccc;
            border-radius: 4px;
            margin-top: 10px;
            overflow: hidden;
            background-color: rgba(0, 0, 0, 0.1);
        }
        
        /* Watermark preview elements */
        .watermark-preview {
            position: absolute;
            padding: 5px 10px;
            background-color: rgba(0, 0, 0, 0.2);
            border-radius: 3px;
            white-space: nowrap;
        }
        
        /* Image watermark preview */
        .watermark-image-preview {
            max-height: 80%;
            max-width: 80%;
        }
        
        /* Animation classes */
        .wm-running-h {
            animation: runHorizontal var(--wm-speed, 10s) linear infinite;
            left: 0 !important; /* Override positioning to ensure animation works */
            right: auto !important;
            width: auto !important;
        }
        
        .wm-running-v {
            animation: runVertical var(--wm-speed, 10s) linear infinite;
            top: 0 !important; /* Override positioning to ensure animation works */
            bottom: auto !important;
            height: auto !important;
        }
        
        .wm-random-move {
            animation: randomMove var(--wm-speed, 10s) ease-in-out infinite;
            /* No position overrides needed for random movement */
        }
        
        .wm-bounce {
            animation: bounce var(--wm-speed, 5s) ease-in-out infinite;
        }
        
        .wm-fade {
            animation: fade var(--wm-speed, 5s) ease-in-out infinite;
        }
        
        /* Animation keyframes */
        @keyframes runHorizontal {
            0% { transform: translateX(-100vw); }
            100% { transform: translateX(100vw); }
        }
        
        @keyframes runVertical {
            0% { transform: translateY(-100vh); }
            100% { transform: translateY(100vh); }
        }
        
        @keyframes randomMove {
            0% { transform: translate(0, 0); }
            20% { transform: translate(30px, -30px); }
            40% { transform: translate(60px, 20px); }
            60% { transform: translate(-20px, 40px); }
            80% { transform: translate(-50px, -20px); }
            100% { transform: translate(0, 0); }
        }
        
        @keyframes bounce {
            0%, 100% { transform: translateY(0); }
            50% { transform: translateY(20px); }
        }
        
        @keyframes fade {
            0%, 100% { opacity: 0.2; }
            50% { opacity: 1; }
        }
    `;
    document.head.appendChild(styleElement);
}

/**
 * Create preview containers for watermark effects
 */
function createPreviewContainers() {
    // Create text watermark preview container
    const textOptionsContainer = document.getElementById('watermark-options-text');
    if (textOptionsContainer) {
        textPreviewContainer = document.createElement('div');
        textPreviewContainer.className = 'watermark-preview-container mt-3';
        textPreviewContainer.innerHTML = '<div class="watermark-preview">Preview Text</div>';
        textOptionsContainer.appendChild(textPreviewContainer);
    }
    
    // Create image watermark preview container
    const imageOptionsContainer = document.getElementById('watermark-options-image');
    if (imageOptionsContainer) {
        imagePreviewContainer = document.createElement('div');
        imagePreviewContainer.className = 'watermark-preview-container mt-3';
        imagePreviewContainer.innerHTML = '<img class="watermark-preview watermark-image-preview" src="" alt="Watermark Preview" style="display: none;">';
        imageOptionsContainer.appendChild(imagePreviewContainer);
    }
}

/**
 * Set up event listeners for watermark controls
 */
function setupEventListeners() {
    // Effect selection change
    const effectSelect = document.getElementById('watermark_effect_select_id');
    if (effectSelect) {
        effectSelect.addEventListener('change', updateWatermarkEffect);
        
        // Show/hide speed option based on selected effect
        effectSelect.addEventListener('change', () => {
            const speedOption = document.getElementById('watermark-speed-option');
            if (speedOption) {
                speedOption.style.display = effectSelect.value === 'static' ? 'none' : 'block';
            }
        });
        
        // Trigger initial update
        setTimeout(() => {
            updateWatermarkEffect();
            
            // Show/hide speed option based on initial selection
            const speedOption = document.getElementById('watermark-speed-option');
            if (speedOption) {
                speedOption.style.display = effectSelect.value === 'static' ? 'none' : 'block';
            }
        }, 500);
    }
    
    // Speed slider change
    const speedSlider = document.querySelector('input[name="watermark_speed"]');
    if (speedSlider) {
        speedSlider.addEventListener('input', updateAnimationSpeed);
    }
    
    // Text watermark changes
    const textInput = document.querySelector('input[name="watermark_text"]');
    if (textInput) {
        textInput.addEventListener('input', updateTextWatermarkPreview);
    }
    
    // Text color changes
    const textColorInput = document.querySelector('input[name="watermark_color"]');
    if (textColorInput) {
        textColorInput.addEventListener('input', updateTextWatermarkPreview);
    }
    
    // Opacity changes for text
    const opacitySlider = document.querySelector('input[name="watermark_opacity_text"]');
    if (opacitySlider) {
        opacitySlider.addEventListener('input', updateTextWatermarkPreview);
    }
    
    // Watermark type selection
    const watermarkTypeRadios = document.querySelectorAll('input[name="watermark_type"]');
    watermarkTypeRadios.forEach(radio => {
        radio.addEventListener('change', () => {
            // Update effect visibility based on watermark type
            const effectsOptions = document.getElementById('watermark-effects-options');
            if (effectsOptions) {
                effectsOptions.style.display = radio.value === 'none' ? 'none' : 'block';
            }
            
            // Reset previews when changing type
            updateWatermarkEffect();
        });
    });
    
    // Image watermark file selection
    const imageFileInput = document.querySelector('input[name="watermark_image_file"]');
    if (imageFileInput) {
        imageFileInput.addEventListener('change', handleImageUpload);
    }
    
    // Image opacity changes
    const imageOpacitySlider = document.querySelector('input[name="watermark_opacity_img"]');
    if (imageOpacitySlider) {
        imageOpacitySlider.addEventListener('input', updateImageWatermarkPreview);
    }
    
    // Initialize based on current state
    setTimeout(() => {
        // Check initial watermark type
        const selectedType = document.querySelector('input[name="watermark_type"]:checked');
        if (selectedType) {
            const effectsOptions = document.getElementById('watermark-effects-options');
            if (effectsOptions) {
                effectsOptions.style.display = selectedType.value === 'none' ? 'none' : 'block';
            }
        }
    }, 500);
}

/**
 * Update watermark effect based on selected option
 */
function updateWatermarkEffect() {
    // Clear any existing animations
    clearAnimations();
    
    const effectSelect = document.getElementById('watermark_effect_select_id');
    if (!effectSelect) return;
    
    const selectedEffect = effectSelect.value;
    const effectConfig = EFFECT_CONFIG[selectedEffect] || EFFECT_CONFIG.static;
    
    // Update text watermark preview
    updateTextWatermarkPreview(effectConfig.previewClass);
    
    // Update image watermark preview
    updateImageWatermarkPreview(effectConfig.previewClass);
    
    // Update animation speed
    updateAnimationSpeed();
}

/**
 * Update animation speed based on slider value
 */
function updateAnimationSpeed() {
    const speedSlider = document.querySelector('input[name="watermark_speed"]');
    if (!speedSlider) return;
    
    // Convert speed value to animation duration (inverse relationship)
    // Higher speed value = shorter duration
    const speedValue = parseInt(speedSlider.value, 10);
    const duration = 200 / speedValue; // 10s at 20, 1s at 200
    
    // Apply to preview containers
    document.documentElement.style.setProperty('--wm-speed', `${duration}s`);
}

/**
 * Update text watermark preview
 */
function updateTextWatermarkPreview(effectClass) {
    if (!textPreviewContainer) return;
    
    const textPreview = textPreviewContainer.querySelector('.watermark-preview');
    if (!textPreview) return;
    
    // Get current values
    const textInput = document.querySelector('input[name="watermark_text"]');
    const colorInput = document.querySelector('input[name="watermark_color"]');
    const opacityInput = document.querySelector('input[name="watermark_opacity_text"]');
    
    // Update preview text
    const text = textInput?.value || 'Preview Text';
    textPreview.textContent = text;
    
    // Update preview color
    if (colorInput) {
        textPreview.style.color = colorInput.value;
    }
    
    // Update preview opacity
    if (opacityInput) {
        const opacity = parseInt(opacityInput.value, 10) / 100;
        textPreview.style.opacity = opacity;
    }
    
    // Update animation class
    if (effectClass) {
        // Remove all animation classes
        Object.values(EFFECT_CONFIG).forEach(config => {
            textPreview.classList.remove(config.previewClass);
        });
        
        // Add the selected animation class
        textPreview.classList.add(effectClass);
    }
    
    // Position the preview
    const positionSelect = document.querySelector('select[name="watermark_position"]');
    if (positionSelect) {
        positionTextWatermark(textPreview, positionSelect.value);
    }
}

/**
 * Position text watermark based on selected position
 */
function positionTextWatermark(element, position) {
    // Reset position
    element.style.top = '';
    element.style.bottom = '';
    element.style.left = '';
    element.style.right = '';
    element.style.transform = '';
    
    // Set position based on selection
    switch (position) {
        case 'top_left':
            element.style.top = '10px';
            element.style.left = '10px';
            break;
        case 'top_right':
            element.style.top = '10px';
            element.style.right = '10px';
            break;
        case 'bottom_left':
            element.style.bottom = '10px';
            element.style.left = '10px';
            break;
        case 'bottom_right':
            element.style.bottom = '10px';
            element.style.right = '10px';
            break;
        case 'center':
            element.style.top = '50%';
            element.style.left = '50%';
            element.style.transform = 'translate(-50%, -50%)';
            break;
        default:
            // Default to bottom right
            element.style.bottom = '10px';
            element.style.right = '10px';
    }
    
    // For running animations, we need special handling
    const effectSelect = document.getElementById('watermark_effect_select_id');
    if (effectSelect) {
        const effect = effectSelect.value;
        
        if (effect === 'running_h') {
            // For horizontal running, only set vertical position
            // The animation will handle horizontal movement
            element.style.left = '0';
            element.style.right = 'auto';
            element.style.transform = 'none';
            
            if (position.includes('top')) {
                element.style.top = '10px';
                element.style.bottom = 'auto';
            } else if (position.includes('bottom')) {
                element.style.top = 'auto';
                element.style.bottom = '10px';
            } else {
                element.style.top = '50%';
                element.style.bottom = 'auto';
                element.style.transform = 'translateY(-50%)';
            }
        } else if (effect === 'running_v') {
            // For vertical running, only set horizontal position
            // The animation will handle vertical movement
            element.style.top = '0';
            element.style.bottom = 'auto';
            element.style.transform = 'none';
            
            if (position.includes('left')) {
                element.style.left = '10px';
                element.style.right = 'auto';
            } else if (position.includes('right')) {
                element.style.left = 'auto';
                element.style.right = '10px';
            } else {
                element.style.left = '50%';
                element.style.right = 'auto';
                element.style.transform = 'translateX(-50%)';
            }
        } else if (effect === 'random_move') {
            // For random movement, center the element initially
            // The animation will handle the movement
            if (position === 'center') {
                element.style.top = '50%';
                element.style.left = '50%';
                element.style.transform = 'translate(-50%, -50%)';
            }
            // For other positions, keep the original positioning
        }
    }
}

/**
 * Handle image upload for watermark preview
 */
function handleImageUpload(event) {
    const file = event.target.files[0];
    if (!file) return;
    
    const reader = new FileReader();
    reader.onload = function(e) {
        const imagePreview = imagePreviewContainer?.querySelector('.watermark-image-preview');
        if (imagePreview) {
            imagePreview.src = e.target.result;
            imagePreview.style.display = 'block';
            updateImageWatermarkPreview();
        }
    };
    reader.readAsDataURL(file);
}

/**
 * Update image watermark preview
 */
function updateImageWatermarkPreview(effectClass) {
    if (!imagePreviewContainer) return;
    
    const imagePreview = imagePreviewContainer.querySelector('.watermark-image-preview');
    if (!imagePreview) return;
    
    // Get opacity value
    const opacityInput = document.querySelector('input[name="watermark_opacity_img"]');
    if (opacityInput) {
        const opacity = parseInt(opacityInput.value, 10) / 100;
        imagePreview.style.opacity = opacity;
    }
    
    // Update animation class
    if (effectClass) {
        // Remove all animation classes
        Object.values(EFFECT_CONFIG).forEach(config => {
            imagePreview.classList.remove(config.previewClass);
        });
        
        // Add the selected animation class
        imagePreview.classList.add(effectClass);
    }
    
    // Position the preview
    const positionSelect = document.querySelector('select[name="watermark_position_img"]');
    if (positionSelect) {
        positionImageWatermark(imagePreview, positionSelect.value);
    }
}

/**
 * Position image watermark based on selected position
 */
function positionImageWatermark(element, position) {
    // Reset position
    element.style.top = '';
    element.style.bottom = '';
    element.style.left = '';
    element.style.right = '';
    element.style.transform = '';
    
    // Set position based on selection
    switch (position) {
        case 'top_left':
            element.style.top = '10px';
            element.style.left = '10px';
            break;
        case 'top_right':
            element.style.top = '10px';
            element.style.right = '10px';
            break;
        case 'bottom_left':
            element.style.bottom = '10px';
            element.style.left = '10px';
            break;
        case 'bottom_right':
            element.style.bottom = '10px';
            element.style.right = '10px';
            break;
        case 'center':
            element.style.top = '50%';
            element.style.left = '50%';
            element.style.transform = 'translate(-50%, -50%)';
            break;
        default:
            // Default to bottom right
            element.style.bottom = '10px';
            element.style.right = '10px';
    }
    
    // For running animations, we need special handling (same as text watermark)
    const effectSelect = document.getElementById('watermark_effect_select_id');
    if (effectSelect) {
        const effect = effectSelect.value;
        
        if (effect === 'running_h') {
            // For horizontal running, only set vertical position
            // The animation will handle horizontal movement
            element.style.left = '0';
            element.style.right = 'auto';
            element.style.transform = 'none';
            
            if (position.includes('top')) {
                element.style.top = '10px';
                element.style.bottom = 'auto';
            } else if (position.includes('bottom')) {
                element.style.top = 'auto';
                element.style.bottom = '10px';
            } else {
                element.style.top = '50%';
                element.style.bottom = 'auto';
                element.style.transform = 'translateY(-50%)';
            }
        } else if (effect === 'running_v') {
            // For vertical running, only set horizontal position
            // The animation will handle vertical movement
            element.style.top = '0';
            element.style.bottom = 'auto';
            element.style.transform = 'none';
            
            if (position.includes('left')) {
                element.style.left = '10px';
                element.style.right = 'auto';
            } else if (position.includes('right')) {
                element.style.left = 'auto';
                element.style.right = '10px';
            } else {
                element.style.left = '50%';
                element.style.right = 'auto';
                element.style.transform = 'translateX(-50%)';
            }
        } else if (effect === 'random_move') {
            // For random movement, center the element initially
            // The animation will handle the movement
            if (position === 'center') {
                element.style.top = '50%';
                element.style.left = '50%';
                element.style.transform = 'translate(-50%, -50%)';
            }
            // For other positions, keep the original positioning
        }
    }
}

/**
 * Clear any active animations
 */
function clearAnimations() {
    if (activeAnimations.textInterval) {
        clearInterval(activeAnimations.textInterval);
        activeAnimations.textInterval = null;
    }
    
    if (activeAnimations.imageInterval) {
        clearInterval(activeAnimations.imageInterval);
        activeAnimations.imageInterval = null;
    }
}