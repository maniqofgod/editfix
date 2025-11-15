// static/js/utils.js
// Berisi fungsi-fungsi bantuan (helpers) yang bisa digunakan di berbagai modul.

/**
 * Menampilkan notifikasi toast Bootstrap 5.
 * @param {string} message - Pesan yang akan ditampilkan.
 * @param {string} type - Tipe toast ('info', 'success', 'warning', 'danger'). Default: 'info'.
 * @param {number} duration - Durasi toast dalam milidetik. Default: 5000.
 */
export function showToast(message, type = 'info', duration = 5000) {
    const toastContainer = document.querySelector('.toast-container');
    if (!toastContainer) {
        console.warn("Toast container (.toast-container) not found in the DOM. Falling back to alert(). Message:", message);
        alert(`${type.toUpperCase()}: ${message}`);
        return;
    }

    const toastId = 'toast-' + Date.now();
    const toastHtml = `
        <div id="${toastId}" class="toast align-items-center text-bg-${type} border-0" role="alert" aria-live="assertive" aria-atomic="true">
            <div class="d-flex">
                <div class="toast-body">
                    ${message}
                </div>
                <button type="button" class="btn-close btn-close-white me-2 m-auto" data-bs-dismiss="toast" aria-label="Close"></button>
            </div>
        </div>`;
    
    toastContainer.insertAdjacentHTML('beforeend', toastHtml);
    
    const toastEl = document.getElementById(toastId);
    if (toastEl) {
        const bsToast = new bootstrap.Toast(toastEl, {
            delay: duration,
            autohide: true
        });
        bsToast.show();
        
        // Hapus elemen dari DOM setelah toast disembunyikan untuk menjaga kebersihan
        toastEl.addEventListener('hidden.bs.toast', () => {
            bsToast.dispose();
            toastEl.remove();
        });
    }
}

/**
 * Mengupdate tampilan preview font berdasarkan pilihan di elemen <select>.
 * @param {HTMLSelectElement} fontSelectElement - Elemen <select> dropdown font.
 * @param {HTMLElement} fontPreviewElement - Elemen untuk menampilkan preview (e.g., <div>).
 */
export function updateFontPreviewDisplay(fontSelectElement, fontPreviewElement) {
    if (!fontSelectElement || !fontPreviewElement) {
        console.warn("Font preview update failed: Missing select or preview element");
        return;
    }
    
    const selectedFontName = fontSelectElement.value || 'Arial'; // Fallback ke Arial
    console.log(`Updating font preview for: ${selectedFontName}`);
    
    // Show loading state
    fontPreviewElement.classList.add('font-preview-loading');
    fontPreviewElement.innerHTML = `
        <div class="text-center">
            <span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span>
            <span>Loading font: ${selectedFontName}...</span>
        </div>
    `;
    
    // Ensure the preview element is visible
    fontPreviewElement.style.display = 'block';
    fontPreviewElement.style.minHeight = '4em';
    fontPreviewElement.style.padding = '0.75em';
    fontPreviewElement.style.border = '1px solid #dee2e6';
    fontPreviewElement.style.borderRadius = '0.25rem';
    fontPreviewElement.style.backgroundColor = '#f8f9fa';
    fontPreviewElement.style.transition = 'all 0.2s ease-in-out';
    
    // Menggunakan CSS variable sebagai fallback jika font custom gagal dimuat
    const cssFontFamily = `"${selectedFontName.replace(/"/g, '\\"')}", var(--bs-font-sans-serif)`;
    
    // Create a more comprehensive preview with sample text
    const sampleText = "AaBbCcDdEe 123 !@#";
    const displayPreview = () => {
        // Remove loading state
        fontPreviewElement.classList.remove('font-preview-loading');
        fontPreviewElement.classList.add('font-preview-visible');
        
        // Apply the font to the preview element
        fontPreviewElement.style.fontFamily = cssFontFamily;
        fontPreviewElement.innerHTML = `
            <div class="d-flex flex-column">
                <span style="font-weight: bold; font-size: 1.1em;">${selectedFontName}</span>
                <div class="mt-2" style="font-size: 1em;">${sampleText}</div>
                <div class="mt-1" style="font-size: 0.8em; font-weight: bold;">BOLD TEXT</div>
                <div class="mt-1" style="font-size: 0.8em; font-style: italic;">Italic Text</div>
            </div>
        `;
        
        // Force a repaint to ensure the font is displayed correctly
        fontPreviewElement.style.opacity = '0.99';
        setTimeout(() => {
            fontPreviewElement.style.opacity = '1';
        }, 50);
    };
    
    // Multiple attempts to load the font
    let attempts = 0;
    const maxAttempts = 3;
    
    const attemptFontLoad = () => {
        attempts++;
        console.log(`Attempt ${attempts} to load font '${selectedFontName}'`);
        
        if (document.fonts && document.fonts.load) {
            // Try to load the font with the Font Loading API
            document.fonts.load(`bold 1em "${selectedFontName}"`)
                .then(() => {
                    console.log(`Font '${selectedFontName}' loaded successfully`);
                    displayPreview();
                })
                .catch(err => {
                    console.warn(`Font '${selectedFontName}' loading error (attempt ${attempts}):`, err);
                    if (attempts < maxAttempts) {
                        // Try again after a delay
                        setTimeout(attemptFontLoad, 200 * attempts);
                    } else {
                        // Display anyway with fallback fonts after max attempts
                        console.warn(`Max attempts reached for font '${selectedFontName}', using fallbacks`);
                        displayPreview();
                    }
                });
        } else {
            // Fallback for browsers without Font Loading API
            console.log(`Font Loading API not available, displaying with fallbacks`);
            displayPreview();
        }
    };
    
    // Start the font loading process
    attemptFontLoad();
}

/**
 * Preloads a set of fonts to ensure they're available for preview
 * @param {Array<string>} fontNames - Array of font names to preload
 */
export function preloadFonts(fontNames) {
    if (!fontNames || !Array.isArray(fontNames)) {
        console.warn("Font preloading failed: Missing font names");
        return Promise.reject(new Error("Invalid font names"));
    }
    
    console.log(`Preloading ${fontNames.length} fonts...`);
    
    // Filter out empty or invalid font names
    const validFontNames = fontNames.filter(name => name && typeof name === 'string' && name.trim() !== '');
    
    if (validFontNames.length === 0) {
        console.warn("No valid font names to preload");
        return Promise.resolve([]);
    }
    
    console.log(`Preloading ${validFontNames.length} valid fonts...`);
    
    // Create a style element with font-display: swap for better loading behavior
    const styleEl = document.createElement('style');
    styleEl.type = 'text/css';
    styleEl.id = 'font-preload-styles';
    
    // Create CSS rules for each font with multiple font weights and styles
    let fontFaceRules = '';
    validFontNames.forEach(fontName => {
        const safeFontName = fontName.replace(/[^a-z0-9]/gi, '-').toLowerCase();
        fontFaceRules += `
            .font-preload-${safeFontName} {
                font-family: "${fontName}", var(--bs-font-sans-serif);
                font-display: swap;
            }
            
            @font-face {
                font-family: "${fontName}";
                font-style: normal;
                font-weight: normal;
                font-display: swap;
            }
            
            @font-face {
                font-family: "${fontName}";
                font-style: italic;
                font-weight: normal;
                font-display: swap;
            }
            
            @font-face {
                font-family: "${fontName}";
                font-style: normal;
                font-weight: bold;
                font-display: swap;
            }
        `;
    });
    
    // Remove any existing preload styles to avoid duplication
    const existingStyle = document.getElementById('font-preload-styles');
    if (existingStyle) {
        existingStyle.remove();
    }
    
    styleEl.textContent = fontFaceRules;
    document.head.appendChild(styleEl);
    
    // Create a div to hold sample text in each font
    const preloadDiv = document.createElement('div');
    preloadDiv.id = 'font-preload-container';
    preloadDiv.style.position = 'absolute';
    preloadDiv.style.visibility = 'hidden';
    preloadDiv.style.width = '0';
    preloadDiv.style.height = '0';
    preloadDiv.style.overflow = 'hidden';
    preloadDiv.style.pointerEvents = 'none';
    
    // Remove any existing preload container
    const existingDiv = document.getElementById('font-preload-container');
    if (existingDiv) {
        existingDiv.remove();
    }
    
    document.body.appendChild(preloadDiv);
    
    // Create a promise for each font
    const fontPromises = validFontNames.map(fontName => {
        return new Promise((resolve) => {
            const safeFontName = fontName.replace(/[^a-z0-9]/gi, '-').toLowerCase();
            
            // Create elements with different styles to force loading of all font variants
            const variants = [
                { weight: 'normal', style: 'normal', text: 'Regular Text' },
                { weight: 'bold', style: 'normal', text: 'Bold Text' },
                { weight: 'normal', style: 'italic', text: 'Italic Text' }
            ];
            
            variants.forEach(variant => {
                const span = document.createElement('span');
                span.className = `font-preload-${safeFontName}`;
                span.textContent = `${fontName} ${variant.text} AaBbCcDdEe123!@#`;
                span.style.fontFamily = `"${fontName}", var(--bs-font-sans-serif)`;
                span.style.fontWeight = variant.weight;
                span.style.fontStyle = variant.style;
                span.style.fontSize = '16px';
                preloadDiv.appendChild(span);
            });
            
            // Try to load the font using the Font Loading API if available
            if (document.fonts && document.fonts.load) {
                // Load multiple variants
                Promise.all([
                    document.fonts.load(`normal 1em "${fontName}"`),
                    document.fonts.load(`bold 1em "${fontName}"`),
                    document.fonts.load(`italic 1em "${fontName}"`)
                ])
                .then(() => {
                    console.log(`Font '${fontName}' and variants loaded successfully via API`);
                    resolve({ name: fontName, loaded: true });
                })
                .catch(err => {
                    console.warn(`Failed to preload font '${fontName}' via API:`, err);
                    // We still resolve but mark as not loaded via API
                    resolve({ name: fontName, loaded: false, error: err });
                });
            } else {
                // Fallback for browsers without Font Loading API
                console.log(`Font Loading API not available for '${fontName}', using CSS fallback`);
                // We still consider this "loaded" even though we can't confirm
                setTimeout(() => resolve({ name: fontName, loaded: true, method: 'css-only' }), 100);
            }
        });
    });
    
    // Return a promise that resolves when all fonts have been processed
    return Promise.all(fontPromises)
        .then(results => {
            console.log(`Font preloading complete. Results:`, results);
            
            // Keep the elements in the DOM longer to ensure fonts stay loaded
            setTimeout(() => {
                try {
                    const container = document.getElementById('font-preload-container');
                    if (container) {
                        // Instead of removing, just hide it better
                        container.style.opacity = '0';
                        container.style.position = 'fixed';
                        container.style.top = '-9999px';
                        container.style.left = '-9999px';
                    }
                    // Keep the style element to maintain font references
                } catch (e) {
                    console.warn('Error handling font preload elements:', e);
                }
            }, 10000); // Keep for 10 seconds
            
            return results;
        });
}

/**
 * Styles the font dropdown options to display each font in its own typeface
 * @param {HTMLSelectElement} fontSelectElement - The font dropdown element to style
 */
export function styleFontDropdownOptions(fontSelectElement) {
    if (!fontSelectElement) {
        console.warn("Font dropdown styling failed: Missing select element");
        return;
    }
    
    console.log(`Styling dropdown options for ${fontSelectElement.id} with ${fontSelectElement.options.length} options`);
    
    // Make sure the select element has the font-dropdown class
    fontSelectElement.classList.add('font-dropdown');
    
    // Apply styles to each option in the dropdown
    Array.from(fontSelectElement.options).forEach(option => {
        const fontName = option.value;
        if (fontName) {
            // Set the font-family directly on the option element with !important
            option.style.cssText += `font-family: "${fontName}", var(--bs-font-sans-serif) !important;`;
            
            // Add data attribute for CSS targeting
            option.setAttribute('data-font', fontName);
            
            // Add class for JavaScript identification
            option.classList.add('font-styled-option');
            
            // Add some padding and increase the height for better visibility
            option.style.padding = '10px 12px';
            option.style.height = 'auto';
            option.style.minHeight = '36px';
            
            // Add a sample of characters with different styles after the font name
            if (!option.textContent.includes(' - Sample:')) {
                // Use HTML content instead of text to show different styles
                option.innerHTML = `
                    <span style="font-family: '${fontName}', var(--bs-font-sans-serif);">
                        ${fontName} -
                        <span style="font-weight: normal;">Aa</span>
                        <span style="font-weight: bold;">Bb</span>
                        <span style="font-style: italic;">Cc</span>
                        <span style="font-weight: bold; font-style: italic;">Dd</span>
                    </span>
                `;
            }
        }
    });
    
    // Style the select element itself
    fontSelectElement.style.cssText += `font-family: "${fontSelectElement.value}", var(--bs-font-sans-serif) !important;`;
    
    // Update the select element when the value changes
    fontSelectElement.addEventListener('change', function() {
        this.style.cssText += `font-family: "${this.value}", var(--bs-font-sans-serif) !important;`;
        
        // Force a repaint to ensure the font is displayed correctly
        this.style.opacity = '0.99';
        setTimeout(() => {
            this.style.opacity = '1';
        }, 50);
    });
    
    // Force a repaint of the select element to ensure styles are applied
    fontSelectElement.style.opacity = '0.99';
    setTimeout(() => {
        fontSelectElement.style.opacity = '1';
    }, 50);
    
    // Log success
    console.log(`Font dropdown styling applied to ${fontSelectElement.id}`);
}