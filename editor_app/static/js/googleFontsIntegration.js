// googleFontsIntegration.js
// Simplified font integration without Google Fonts dependency for subtitle fonts

/**
 * Simple font preview function without Google Fonts API dependency
 * @param {HTMLSelectElement} fontSelectElement - The font dropdown element
 * @param {HTMLElement} previewElement - Element to show the preview in
 * @param {Array} fonts - Array of font objects (system fonts only)
 */
export function createFontPreview(fontSelectElement, previewElement, fonts) {
    if (!fontSelectElement || !previewElement) {
        console.warn("[FontPreview] Missing elements for preview");
        return;
    }

    // Function to update the preview
    const updatePreview = () => {
        const selectedFont = fontSelectElement.value;
        if (!selectedFont) {
            previewElement.innerHTML = `
                <div class="font-preview p-2 border rounded">
                    <div class="alert alert-info mb-0">Memuat daftar font...</div>
                </div>
            `;
            return;
        }

        // Find the font in our fonts array to get category info
        const fontInfo = fonts.find(f => f.family.toLowerCase() === selectedFont.toLowerCase());
        const fontCategory = fontInfo?.category || 'sans-serif';

        // Create a comprehensive preview with sample text
        previewElement.innerHTML = `
            <div class="font-preview p-2 border rounded">
                <div class="d-flex justify-content-between align-items-center mb-2">
                    <span class="fw-bold fs-5" style="font-family: '${selectedFont}', ${fontCategory};">${selectedFont}</span>
                    <span class="badge bg-secondary">${fontCategory}</span>
                </div>
                <div class="regular-sample" style="font-family: '${selectedFont}', ${fontCategory};">AaBbCcDdEe 123 !@#</div>
                <div class="d-flex mt-2">
                    <div class="me-3" style="font-family: '${selectedFont}', ${fontCategory};"><strong>Bold:</strong> <span style="font-weight: bold;">AaBbCc</span></div>
                    <div style="font-family: '${selectedFont}', ${fontCategory};"><em>Italic:</em> <span style="font-style: italic;">AaBbCc</span></div>
                </div>
            </div>
        `;
    };

    // Update preview when font changes
    fontSelectElement.addEventListener('change', updatePreview);

    // Initial preview
    updatePreview();
}

/**
 * Simplified font dropdown styling without Google Fonts dependency
 * @param {HTMLSelectElement} fontSelectElement - The font dropdown element to style
 * @param {Array} fonts - Array of font objects from the API
 */
export function styleGoogleFontDropdown(fontSelectElement, fonts) {
    if (!fontSelectElement) {
        console.warn("[FontStyle] Missing select element for styling");
        return;
    }

    console.log(`[FontStyle] Styling dropdown options for ${fontSelectElement.id}`);

    // Add the font-dropdown class for basic styling
    fontSelectElement.classList.add('font-dropdown');

    // Apply styles to each option in the dropdown
    Array.from(fontSelectElement.options).forEach(option => {
        const fontName = option.value;
        if (fontName && fontName !== 'Memuat...') {
            // Find the font in our fonts array to get category info
            const fontInfo = fonts.find(f => f.family.toLowerCase() === fontName.toLowerCase());
            const fontCategory = fontInfo?.category || 'sans-serif';

            // Set the font-family directly on the option element
            option.style.fontFamily = `"${fontName}", ${fontCategory}`;

            // Add data attributes for additional styling
            option.setAttribute('data-font', fontName);
            option.setAttribute('data-category', fontCategory);

            // Set the option text to show the font name in its own typeface
            option.textContent = fontName;
        }
    });

    // Style the select element itself with the currently selected font
    if (fontSelectElement.value && fontSelectElement.value !== 'Memuat...') {
        const selectedFont = fontSelectElement.value;
        const fontInfo = fonts.find(f => f.family.toLowerCase() === selectedFont.toLowerCase());
        const fontCategory = fontInfo?.category || 'sans-serif';
        fontSelectElement.style.fontFamily = `"${selectedFont}", ${fontCategory}`;
    }

    // Update the select element when the value changes
    fontSelectElement.addEventListener('change', function() {
        const selectedFont = this.value;
        if (selectedFont && selectedFont !== 'Memuat...') {
            const fontInfo = fonts.find(f => f.family.toLowerCase() === selectedFont.toLowerCase());
            const fontCategory = fontInfo?.category || 'sans-serif';
            this.style.fontFamily = `"${selectedFont}", ${fontCategory}`;
        }
    });
}

/**
 * Dummy function for backward compatibility - tidak lagi menggunakan Google Fonts
 * @param {Array} fonts - Array of font objects
 * @returns {Promise} - Promise that resolves immediately
 */
export function loadGoogleFonts(fonts) {
    console.log("[FontLoad] Google Fonts loading disabled - using system fonts only");
    return Promise.resolve(fonts || []);
}

/**
 * Loads a batch of fonts from Google Fonts
 * @param {string} url - The Google Fonts URL for this batch
 * @param {number} batchIndex - The index of this batch
 * @returns {Promise} - Promise that resolves when the batch is loaded
 */
function loadFontBatch(url, batchIndex) {
    
    return new Promise((resolve, reject) => {
        // Create a link element for the Google Fonts stylesheet
        const linkElement = document.createElement('link');
        linkElement.rel = 'stylesheet';
        linkElement.href = url;
        linkElement.id = `google-fonts-stylesheet-batch-${batchIndex}`;
        
        // Add the link to the document head
        document.head.appendChild(linkElement);
        
        // Resolve the promise when the stylesheet is loaded
        linkElement.onload = () => {
            console.log(`[GoogleFonts] Successfully loaded batch ${batchIndex}`);
            resolve();
        };
        
        linkElement.onerror = (error) => {
            console.error(`[GoogleFonts] Error loading batch ${batchIndex}:`, error);
            // Resolve anyway to not block other batches
            resolve();
        };
        
        // Set a timeout to resolve anyway after 5 seconds
        setTimeout(() => {
            if (linkElement.sheet === null) {
                console.warn(`[GoogleFonts] Timeout loading batch ${batchIndex}, continuing anyway`);
                resolve();
            }
        }, 5000);
    });
}
