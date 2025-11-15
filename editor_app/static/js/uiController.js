// static/js/uiController.js
// Mengelola semua logika untuk menampilkan atau menyembunyikan elemen UI secara kondisional.

/**
 * Fungsi utama untuk setup logika tampilan kondisional.
 * @param {HTMLFormElement} editorForm - Elemen form utama.
 * @param {string} controlName - Atribut 'name' dari elemen kontrol (radio/select).
 * @param {Object} displayMap - Mapping: { 'value_kontrol': '#id_elemen_target' }
 * @param {Function|null} changeCallback - Fungsi opsional yang dipanggil setelah visibilitas diubah.
 */
function setupConditionalDisplay(editorForm, controlName, displayMap = {}, changeCallback = null) {
    if (!editorForm) return;
    const controls = editorForm.querySelectorAll(`[name="${controlName}"]`);
    if (controls.length === 0) return;

    const toggleVisibility = () => {
        const activeControl = editorForm.querySelector(`input[name="${controlName}"]:checked`) || editorForm.querySelector(`select[name="${controlName}"]`);
        const selectedValue = activeControl ? activeControl.value : null;

        // Sembunyikan semua elemen di map terlebih dahulu
        Object.values(displayMap).forEach(selector => {
            const el = document.querySelector(selector);
            if (el) el.style.display = 'none';
        });

        // Tampilkan elemen yang cocok dengan nilai terpilih
        if (selectedValue && displayMap[selectedValue]) {
            const targetEl = document.querySelector(displayMap[selectedValue]);
            if (targetEl) targetEl.style.display = 'block';
        }

        // Panggil callback jika ada
        if (changeCallback) {
            changeCallback(selectedValue);
        }
    };

    controls.forEach(control => control.addEventListener('change', toggleVisibility));
    
    // Panggil sekali untuk state awal
    toggleVisibility();
}

// Inisialisasi utama untuk semua logika UI kondisional
export function initializeUiController(elements) {
    const { editorForm } = elements;

    if (!editorForm) {
        console.error("[UIController] Editor form not found. UI logic will not be initialized.");
        return;
    }

    // Helper function to link a range slider with its value display
    function setupRangeSlider(name, unit = '') {
        const slider = editorForm.querySelector(`[name="${name}"]`);
        const display = editorForm.querySelector(`.${name.replace(/_/g, '-')}-value`);
        if (slider && display) {
            const updateDisplay = () => { display.textContent = slider.value; };
            slider.addEventListener('input', updateDisplay);
            updateDisplay();
        }
    }

    // -- Logika Utama --
    setupConditionalDisplay(editorForm, 'ai_output_mode', {
        'hightlight': '#hightlight-options',
        'clips_cut': '#clips_cut-options',
        'bundle': '#bundle-options',
        'merge': '#merge-options',
        'picture_in_picture': '#picture-in-picture-options'
    }, (selectedValue) => {
        // Handle special logic for merge mode
        handleMergeModeUI(selectedValue);
    });
    
    // -- Logika Audio --
    setupConditionalDisplay(editorForm, 'audio_mode', {
        'original': '#original-audio-volume-control',
        'replace': '#audio-replace-options'
    });
    setupConditionalDisplay(editorForm, 'audio_source', {
        'library': '#audio-source-library-div',
        'local': '#audio-source-local-div',
        'search': '#audio-source-search-div'
    });

    // -- Logika Visuals (Layout) --
    // (No conditional logic needed for layout after removing split screen)

    // -- Logika Visuals (Watermark) --
    setupConditionalDisplay(editorForm, 'watermark_type', {
        'text': '#watermark-text-options',
        'image': '#watermark-image-options'
    });
    
    setupConditionalDisplay(editorForm, 'watermark_effect_type', {
        'static': '#watermark-static-options',
        'scroll': '#watermark-scroll-options',
        'random': '#watermark-random-options'
    });

    // Inisialisasi semua slider
    setupRangeSlider('watermark_opacity');
    setupRangeSlider('watermark_image_opacity');
    setupRangeSlider('watermark_scroll_duration');
    setupRangeSlider('watermark_scroll_y_position');
    setupRangeSlider('watermark_random_interval');

    // -- Logika Autocaption --
    const autocaptionSwitch = editorForm.querySelector('#autocaption_enabled');
    const autocaptionOptions = editorForm.querySelector('#autocaption-options');

    if (autocaptionSwitch && autocaptionOptions) {
        const toggleAutocaptionOptions = () => {
            autocaptionOptions.style.display = autocaptionSwitch.checked ? 'block' : 'none';
        };
        autocaptionSwitch.addEventListener('change', toggleAutocaptionOptions);
        toggleAutocaptionOptions(); // Initial state
    }

    // -- Logika Video Effects --
    const videoEffectsSwitch = editorForm.querySelector('#video_effects_enabled');
    const videoEffectsOptions = editorForm.querySelector('#video-effects-options');

    if (videoEffectsSwitch && videoEffectsOptions) {
        const toggleVideoEffectsOptions = () => {
            videoEffectsOptions.style.display = videoEffectsSwitch.checked ? 'block' : 'none';
        };
        videoEffectsSwitch.addEventListener('change', toggleVideoEffectsOptions);
        toggleVideoEffectsOptions(); // Initial state
    }

    // -- Logika Auto Translate --
    const autoTranslateSwitch = editorForm.querySelector('#auto_translate_enabled');
    const targetLanguageContainer = editorForm.querySelector('#target-language-container');

    if (autoTranslateSwitch && targetLanguageContainer) {
        const toggleTranslateOptions = () => {
            targetLanguageContainer.style.display = autoTranslateSwitch.checked ? 'block' : 'none';
        };
        autoTranslateSwitch.addEventListener('change', toggleTranslateOptions);
        toggleTranslateOptions(); // Initial state
    }

    // Sinkronisasi color picker dan input teks untuk caption
    const captionColorPicker = editorForm.querySelector('input[name="caption_color"]');
    const captionColorHex = editorForm.querySelector('input[name="caption_color_hex"]');
    if (captionColorPicker && captionColorHex) {
        captionColorPicker.addEventListener('input', () => {
            captionColorHex.value = captionColorPicker.value;
        });
        captionColorHex.addEventListener('input', () => {
            captionColorPicker.value = captionColorHex.value;
        });
    }

    // Logika untuk menampilkan opsi efek caption (highlight, outline, shadow)
    setupConditionalDisplay(editorForm, 'caption_effect', {
        'highlight': '#caption-highlight-options',
        'outline': '#caption-outline-options',
        'shadow': '#caption-shadow-options'
    });

    // Helper untuk sinkronisasi color picker dan input teks
    function syncColorInputs(pickerName, hexName) {
        const colorPicker = editorForm.querySelector(`input[name="${pickerName}"]`);
        const colorHex = editorForm.querySelector(`input[name="${hexName}"]`);
        if (colorPicker && colorHex) {
            colorPicker.addEventListener('input', () => { colorHex.value = colorPicker.value; });
            colorHex.addEventListener('input', () => { colorPicker.value = colorHex.value; });
        }
    }

    // Sinkronisasi semua color picker di UI
    syncColorInputs('caption_color', 'caption_color_hex');
    syncColorInputs('caption_highlight_color', 'caption_highlight_color_hex');
    syncColorInputs('caption_outline_color', 'caption_outline_color_hex');
    syncColorInputs('caption_shadow_color', 'caption_shadow_color_hex');
    syncColorInputs('title_color', 'title_color_hex');
    syncColorInputs('watermark_color', 'watermark_color_hex');

    // -- Logika Picture-in-Picture Border Options --
    const pipBorderSwitch = editorForm.querySelector('#pip_border_enabled');
    const pipBorderOptions = editorForm.querySelector('#border-options');

    if (pipBorderSwitch && pipBorderOptions) {
        const togglePipBorderOptions = () => {
            pipBorderOptions.style.display = pipBorderSwitch.checked ? 'block' : 'none';
        };
        pipBorderSwitch.addEventListener('change', togglePipBorderOptions);
        togglePipBorderOptions(); // Initial state
    }


    // Handle special UI behavior for merge mode
    function handleMergeModeUI(selectedValue) {
        const videoLayoutSelect = document.getElementById('video_layout_select');
        const layoutTitleContainer = document.getElementById('layout-title-container');
        const titleFontContainer = document.getElementById('title-font-container');

        if (selectedValue === 'merge') {
            // Disable template layout for merge mode
            if (videoLayoutSelect) {
                videoLayoutSelect.value = 'original';
                videoLayoutSelect.disabled = true;
                videoLayoutSelect.style.opacity = '0.6';
                videoLayoutSelect.style.cursor = 'not-allowed';

                // Add visual indicator
                let disabledIndicator = videoLayoutSelect.parentNode.querySelector('.merge-disabled-indicator');
                if (!disabledIndicator) {
                    disabledIndicator = document.createElement('small');
                    disabledIndicator.className = 'text-muted merge-disabled-indicator';
                    disabledIndicator.style.display = 'block';
                    disabledIndicator.style.marginTop = '0.25rem';
                    disabledIndicator.textContent = 'Dinonaktifkan otomatis dalam mode merge';
                    videoLayoutSelect.parentNode.appendChild(disabledIndicator);
                }
            }

            // Keep font-related elements visible for merge mode (user wants to see them)
            if (titleFontContainer) {
                titleFontContainer.style.display = '';
            }

            // Show success message for font settings
            console.log("[UIController] Font settings are now visible in merge mode");
        } else {
            // Re-enable template layout for other modes
            if (videoLayoutSelect) {
                videoLayoutSelect.disabled = false;
                videoLayoutSelect.style.opacity = '1';
                videoLayoutSelect.style.cursor = '';

                // Remove disabled indicator
                const disabledIndicator = videoLayoutSelect.parentNode.querySelector('.merge-disabled-indicator');
                if (disabledIndicator) {
                    disabledIndicator.remove();
                }
            }

            // Show font-related elements for non-merge modes
            if (titleFontContainer) {
                titleFontContainer.style.display = '';
            }
        }
    }

    console.log("[UIController] UI conditional logic initialized.");
}
