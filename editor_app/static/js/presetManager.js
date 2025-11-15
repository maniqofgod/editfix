// static/js/presetManager.js
import { showToast, updateFontPreviewDisplay } from './utils.js';

export function initializePresetManager(elements, jsData) {
    const { 
        savePresetActionButton, newPresetNameInputField, presetSelectorDropdown,
        loadPresetActionButton, deletePresetActionButton,
        editorForm, watermarkFontFamilySelector, watermarkFontPreviewArea,
        captionFontFamilySelector, captionFontPreviewArea 
    } = elements;

    if (!savePresetActionButton || !loadPresetActionButton || !deletePresetActionButton || !editorForm) {
        console.warn("PresetManager: One or more essential preset elements are missing. Functionality will be disabled.");
        return;
    }

    // --- SAVE PRESET LOGIC ---
    savePresetActionButton.addEventListener('click', async function() {
        const presetName = newPresetNameInputField.value.trim();
        if (!presetName) {
            showToast('Nama preset tidak boleh kosong.', 'warning');
            return;
        }

        const settingsToSave = {};
        const formData = new FormData(editorForm);
        const excludedFields = new Set(['csrf_token', 'source_media_ids[]', 'local_audio_file', 'watermark_image_file', 'video-files-input-ajax', 'soundcloud_query_input_text']);

        for (const [key, value] of formData.entries()) {
            if (!excludedFields.has(key)) {
                settingsToSave[key] = value;
            }
        }
        editorForm.querySelectorAll('input[type="checkbox"], input[type="switch"]').forEach(cb => {
            if (!excludedFields.has(cb.name)) {
                settingsToSave[cb.name] = cb.checked ? 'on' : 'off';
            }
        });
        
        this.disabled = true;
        this.innerHTML = '<span class="spinner-border spinner-border-sm"></span> Menyimpan...';

        try {
            const response = await fetch(jsData.savePresetUrl, {
                method: 'POST',
                headers: { 
                    'Content-Type': 'application/json',
                    'X-CSRFToken': editorForm.querySelector('input[name="csrf_token"]')?.value || ''
                },
                body: JSON.stringify({ preset_name: presetName, settings: settingsToSave })
            });
            const result = await response.json();

            if (response.ok && result.status === 'success') {
                showToast(result.message, 'success');
                newPresetNameInputField.value = '';
                if (result.preset && result.preset.id) {
                    let option = presetSelectorDropdown.querySelector(`option[value="${result.preset.id}"]`);
                    if (option) {
                        option.textContent = result.preset.name;
                    } else {
                        option = new Option(result.preset.name, result.preset.id);
                        presetSelectorDropdown.add(option);
                    }
                    presetSelectorDropdown.value = result.preset.id;
                }
            } else {
                showToast(result.message || 'Gagal menyimpan preset.', 'danger');
            }
        } catch (error) {
            console.error('Error saving preset:', error);
            showToast('Kesalahan jaringan saat menyimpan preset.', 'danger');
        } finally {
            this.disabled = false;
            this.innerHTML = '<i class="bi bi-save"></i> Simpan';
        }
    });

    // --- LOAD PRESET LOGIC ---
    loadPresetActionButton.addEventListener('click', async function() {
        const presetId = presetSelectorDropdown.value;
        if (!presetId) {
            showToast('Silakan pilih preset yang ingin dimuat.', 'warning');
            return;
        }

        this.disabled = true;
        this.innerHTML = '<span class="spinner-border spinner-border-sm"></span>';

        try {
            const loadUrl = jsData.loadPresetUrlTemplate.replace('0', presetId);
            const response = await fetch(loadUrl);
            if (!response.ok) throw new Error(`Failed to load preset (Status ${response.status})`);
            
            const settingsToLoad = await response.json();
            if (settingsToLoad.error) {
                showToast(settingsToLoad.error, 'danger');
                return;
            }

            Object.entries(settingsToLoad).forEach(([key, value]) => {
                const formElements = editorForm.elements[key];
                if (!formElements) return;

                const el = formElements.length ? formElements[0] : formElements;

                if (el.type === 'checkbox' || el.type === 'switch') {
                    el.checked = (String(value).toLowerCase() === 'on' || value === true);
                } else if (el.nodeName === 'INPUT' && el.type === 'radio') {
                    const radioToSelect = editorForm.querySelector(`input[name="${key}"][value="${value}"]`);
                    if (radioToSelect) radioToSelect.checked = true;
                } else if (el.type !== 'file') {
                    el.value = value;
                }
                
                el.dispatchEvent(new Event('change', { bubbles: true }));
            });

            // Manually trigger 'change' events on all elements to ensure UI consistency
            // and 'input' events for specific controls that need it for visual updates.
            Object.values(editorForm.elements).forEach(el => {
                if (settingsToLoad.hasOwnProperty(el.name)) {
                    if (el.type === 'range' || el.name === 'original_video_volume_mix' || el.name === 'bgm_volume_mix_percent') {
                        el.dispatchEvent(new Event('input', { bubbles: true }));
                    }
                    el.dispatchEvent(new Event('change', { bubbles: true }));
                }
            });

            if(watermarkFontFamilySelector && watermarkFontPreviewArea) updateFontPreviewDisplay(watermarkFontFamilySelector, watermarkFontPreviewArea);
            if(captionFontFamilySelector && captionFontPreviewArea) updateFontPreviewDisplay(captionFontFamilySelector, captionFontPreviewArea);

            showToast(`Preset '${presetSelectorDropdown.options[presetSelectorDropdown.selectedIndex].text}' berhasil dimuat.`, 'success');
        } catch (error) {
            console.error('Error loading preset:', error);
            showToast('Kesalahan jaringan atau error saat memuat preset.', 'danger');
        } finally {
            this.disabled = false;
            this.innerHTML = '<i class="bi bi-folder2-open"></i> Muat';
        }
    });

    // --- DELETE PRESET LOGIC ---
    deletePresetActionButton.addEventListener('click', async function() {
        const presetId = presetSelectorDropdown.value;
        if (!presetId) {
            showToast('Pilih preset yang ingin dihapus.', 'warning');
            return;
        }

        const presetName = presetSelectorDropdown.options[presetSelectorDropdown.selectedIndex].text;
        if (!confirm(`Anda yakin ingin menghapus preset "${presetName}"?`)) {
            return;
        }

        this.disabled = true;
        this.innerHTML = '<span class="spinner-border spinner-border-sm"></span>';

        try {
            const deleteUrl = `/processing/presets/delete/${presetId}`;
            const response = await fetch(deleteUrl, {
                method: 'POST',
                headers: { 
                    'Content-Type': 'application/json',
                    'X-CSRFToken': editorForm.querySelector('input[name="csrf_token"]')?.value || ''
                },
            });
            const result = await response.json();

            if (response.ok && result.status === 'success') {
                showToast(result.message, 'success');
                presetSelectorDropdown.remove(presetSelectorDropdown.selectedIndex);
                presetSelectorDropdown.value = '';
            } else {
                showToast(result.message || 'Gagal menghapus preset.', 'danger');
            }
        } catch (error) {
            console.error('Error deleting preset:', error);
            showToast('Kesalahan jaringan saat menghapus preset.', 'danger');
        } finally {
            this.disabled = false;
            this.innerHTML = '<i class="bi bi-trash3"></i>';
        }
    });

    console.log("[PresetManager] Initialized.");
}
