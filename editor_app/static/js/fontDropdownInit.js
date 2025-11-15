// fontDropdownInit.js
// System fonts only - no Google Fonts dependency for reliability

document.addEventListener('DOMContentLoaded', function() {
    const jsData = document.getElementById('js-data');
    const getFontsUrl = jsData.dataset.getFontsUrl;

    const fontSelectors = [
        '#title-font-family-select',
        '#watermark-font-family-select'
    ];

    // Selector khusus untuk caption font (sistem saja)
    const captionFontSelector = '#caption-font-family-select';

    async function initializeFontFeature() {
        console.log("[Font Init] Starting font initialization...");

        // Set initial loading state for all dropdowns
        fontSelectors.forEach(selector => {
            const dropdown = document.querySelector(selector);
            if (dropdown) {
                dropdown.innerHTML = '<option>Memuat...</option>';
                dropdown.disabled = true;
            }
        });

        // Set loading state for caption font dropdown
        const captionDropdown = document.querySelector(captionFontSelector);
        if (captionDropdown) {
            captionDropdown.innerHTML = '<option>Memuat font sistem...</option>';
            captionDropdown.disabled = true;
        }

        // Simplified font loading untuk menghindari masalah Google Fonts API
        try {
            // Load hardcoded system fonts untuk semua dropdown - menghindari masalah API
            const systemFonts = [
                {'family': 'Arial', 'category': 'sans-serif'},
                {'family': 'Helvetica', 'category': 'sans-serif'},
                {'family': 'Verdana', 'category': 'sans-serif'},
                {'family': 'Calibri', 'category': 'sans-serif'},
                {'family': 'Segoe UI', 'category': 'sans-serif'},
                {'family': 'Tahoma', 'category': 'sans-serif'},
                {'family': 'Times New Roman', 'category': 'serif'},
                {'family': 'Georgia', 'category': 'serif'},
                {'family': 'Courier New', 'category': 'monospace'},
                {'family': 'Impact', 'category': 'display'},
                {'family': 'Arial Black', 'category': 'display'},
                {'family': 'Comic Sans MS', 'category': 'display'}
            ];

            console.log(`[Font Init] Using ${systemFonts.length} system fonts for all dropdowns.`);

            // Populate semua dropdown dengan system fonts saja
            fontSelectors.forEach(selector => {
                const dropdown = document.querySelector(selector);
                if (dropdown) {
                    dropdown.innerHTML = ''; // Clear loading message

                    // Add a default Arial option
                    const defaultOption = document.createElement('option');
                    defaultOption.value = 'Arial';
                    defaultOption.textContent = 'Arial (Sistem)';
                    defaultOption.style.fontFamily = 'Arial, sans-serif';
                    dropdown.appendChild(defaultOption);

                    // Populate with system fonts only - TIDAK ADA GOOGLE FONTS
                    systemFonts.forEach(font => {
                        const option = document.createElement('option');
                        option.value = font.family;
                        option.textContent = `${font.family} (${font.category})`;
                        option.style.fontFamily = `${font.family}, ${font.category}`;
                        dropdown.appendChild(option);
                    });

                    dropdown.disabled = false;
                    console.log(`[Font Init] System fonts loaded for ${selector}`);
                }
            });

            // Setup preview untuk watermark juga
            const watermarkPreview = document.getElementById('watermark-font-preview');
            if (watermarkPreview) {
                const watermarkPreviewUpdate = () => {
                    const selectedFont = document.querySelector('#watermark-font-family-select').value;
                    if (selectedFont) {
                        const fontInfo = systemFonts.find(f => f.family === selectedFont);
                        const fontCategory = fontInfo?.category || 'sans-serif';

                        watermarkPreview.innerHTML = `
                            <div class="font-preview p-2 border rounded">
                                <div class="d-flex justify-content-between align-items-center mb-2">
                                    <span class="fw-bold fs-5" style="font-family: '${selectedFont}', ${fontCategory};">${selectedFont}</span>
                                    <span class="badge bg-secondary">${fontCategory}</span>
                                </div>
                                <div class="regular-sample" style="font-family: '${selectedFont}', ${fontCategory};">AaBbCcDdEe 123 !@#</div>
                            </div>
                        `;
                    }
                };

                // Update preview when font changes
                document.querySelector('#watermark-font-family-select').addEventListener('change', watermarkPreviewUpdate);

                // Initial preview
                watermarkPreviewUpdate();
            }

            console.log("[Font Init] System fonts initialization complete - NO GOOGLE FONTS DEPENDENCY.");

        } catch (error) {
            console.error("[Font Init] Failed to initialize system fonts:", error);
            // Fallback untuk semua dropdowns
            fontSelectors.forEach(selector => {
                const dropdown = document.querySelector(selector);
                if (dropdown) {
                    dropdown.innerHTML = '<option value="Arial">Arial (Sistem)</option>';
                    dropdown.disabled = false;
                }
            });
        }

        // Load system fonts untuk caption/subtitle dropdown
        try {
            console.log(`[Font Init] Loading system fonts for caption/subtitle`);

            // System fonts yang handal untuk subtitle - hardcoded untuk menghindari masalah
            const captionFonts = [
                {'family': 'Arial', 'category': 'sans-serif'},
                {'family': 'Helvetica', 'category': 'sans-serif'},
                {'family': 'Verdana', 'category': 'sans-serif'},
                {'family': 'Calibri', 'category': 'sans-serif'},
                {'family': 'Segoe UI', 'category': 'sans-serif'},
                {'family': 'Tahoma', 'category': 'sans-serif'},
                {'family': 'Times New Roman', 'category': 'serif'},
                {'family': 'Georgia', 'category': 'serif'},
                {'family': 'Courier New', 'category': 'monospace'},
                {'family': 'Impact', 'category': 'display'},
                {'family': 'Arial Black', 'category': 'display'},
                {'family': 'Comic Sans MS', 'category': 'display'}
            ];

            console.log(`[Font Init] Using ${captionFonts.length} system fonts for caption/subtitle.`);

            // Populate caption font dropdown dengan system fonts
            if (captionDropdown) {
                captionDropdown.innerHTML = ''; // Clear loading message

                // Add default Arial option
                const defaultOption = document.createElement('option');
                defaultOption.value = 'Arial';
                defaultOption.textContent = 'Arial (Sistem)';
                defaultOption.style.fontFamily = 'Arial, sans-serif';
                captionDropdown.appendChild(defaultOption);

                // Populate dengan system fonts only - TIDAK ADA GOOGLE FONTS
                captionFonts.forEach(font => {
                    const option = document.createElement('option');
                    option.value = font.family;
                    option.textContent = `${font.family} (${font.category})`;
                    option.style.fontFamily = `${font.family}, ${font.category}`;
                    captionDropdown.appendChild(option);
                });

                captionDropdown.disabled = false;
                console.log("[Font Init] System fonts loaded for caption/subtitle - NO GOOGLE FONTS DEPENDENCY.");
            }

            // Setup preview untuk caption/subtitle font
            const captionPreview = document.getElementById('caption-font-preview');
            if (captionPreview) {
                const captionPreviewUpdate = () => {
                    const selectedFont = document.querySelector('#caption-font-family-select').value;
                    if (selectedFont) {
                        const fontInfo = captionFonts.find(f => f.family === selectedFont);
                        const fontCategory = fontInfo?.category || 'sans-serif';

                        captionPreview.innerHTML = `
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
                    }
                };

                // Update preview when font changes
                document.querySelector('#caption-font-family-select').addEventListener('change', captionPreviewUpdate);

                // Initial preview
                captionPreviewUpdate();
            }

        } catch (error) {
            console.error("[Font Init] Failed to initialize system fonts for caption:", error);
            // Fallback to basic Arial option
            if (captionDropdown) {
                captionDropdown.innerHTML = '<option value="Arial">Arial (Sistem)</option>';
                captionDropdown.disabled = false;
            }
        }

        console.log("[Font Init] Font initialization complete.");
    }

    initializeFontFeature();
});
