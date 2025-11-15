// editor_app/static/js/watermarkPresetManager.js
import { showToast } from './utils.js';

const WATERMARK_FIELD_IDS = [
    'watermark_type_select', 'watermark_text', 'watermark_effect_type', 
    'watermark_position', 'watermark_scroll_duration', 'watermark_scroll_y_position',
    'watermark_random_interval', 'watermark_font_family-select', 'watermark_color',
    'watermark_color_hex', 'watermark_font_size', 'watermark_opacity', 'watermark_image_id',
    'watermark_image_position', 'watermark_image_size', 'watermark_image_opacity'
];

function getWatermarkSettings(form) {
    const settings = {};
    WATERMARK_FIELD_IDS.forEach(id => {
        const element = form.querySelector(`[name="${id.replace('-select', '')}"]`);
        if (element) {
            settings[id] = element.value;
        }
    });
    return settings;
}

function applyWatermarkSettings(form, settings) {
    // First, set the main watermark type and trigger its change event
    // to ensure the correct conditional sections are displayed.
    const watermarkTypeSelect = form.querySelector('[name="watermark_type"]');
    if (watermarkTypeSelect && settings['watermark_type_select'] !== undefined) {
        watermarkTypeSelect.value = settings['watermark_type_select'];
        watermarkTypeSelect.dispatchEvent(new Event('change', { bubbles: true }));
    }

    // Now, apply the rest of the settings
    WATERMARK_FIELD_IDS.forEach(id => {
        // Skip the one we just handled
        if (id === 'watermark_type_select') return;

        const elementName = id.replace('-select', '');
        const element = form.querySelector(`[name="${elementName}"]`);
        
        if (element && settings[id] !== undefined) {
            element.value = settings[id];
            // Manually trigger events for other controls that need it
            if (element.tagName === 'SELECT') {
                element.dispatchEvent(new Event('change', { bubbles: true }));
            }
            if (element.type === 'range') {
                element.dispatchEvent(new Event('input', { bubbles: true }));
            }
        }
    });
    showToast('Preset watermark dimuat.', 'success');
}

export function initializeWatermarkPresetManager(elements, jsData) {
    const { editorForm } = elements;
    const saveBtn = document.getElementById('save-watermark-preset-btn');
    const loadSelect = document.getElementById('watermark-preset-select');
    const deleteBtn = document.getElementById('delete-watermark-preset-btn');

    if (!saveBtn || !loadSelect || !deleteBtn) {
        console.warn('Watermark preset elements not found, manager not initialized.');
        return;
    }

    const csrfToken = editorForm.querySelector('input[name="csrf_token"]').value;

    saveBtn.addEventListener('click', async () => {
        const presetName = prompt('Masukkan nama untuk preset watermark ini:');
        if (!presetName || presetName.trim() === '') {
            showToast('Nama preset tidak boleh kosong.', 'warning');
            return;
        }

        const settings = getWatermarkSettings(editorForm);
        
        try {
            const response = await fetch(jsData.saveWatermarkPresetUrl, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
                body: JSON.stringify({ preset_name: presetName, settings: settings })
            });
            const data = await response.json();
            if (response.ok) {
                showToast(data.message, 'success');
                const newOption = new Option(data.preset.name, data.preset.id);
                loadSelect.add(newOption);
                newOption.selected = true;
                deleteBtn.disabled = false;
            } else {
                showToast(data.message || 'Gagal menyimpan preset.', 'danger');
            }
        } catch (error) {
            showToast('Error jaringan saat menyimpan preset.', 'danger');
        }
    });

    loadSelect.addEventListener('change', async () => {
        const presetId = loadSelect.value;
        if (!presetId) {
            deleteBtn.disabled = true;
            return;
        }
        deleteBtn.disabled = false;

        try {
            const loadUrl = jsData.loadWatermarkPresetUrlTemplate.replace('0', presetId);
            const response = await fetch(loadUrl);
            if (response.ok) {
                const settings = await response.json();
                applyWatermarkSettings(editorForm, settings);
            } else {
                showToast('Gagal memuat data preset.', 'danger');
            }
        } catch (error) {
            showToast('Error jaringan saat memuat preset.', 'danger');
        }
    });

    deleteBtn.addEventListener('click', async () => {
        const selectedOption = loadSelect.options[loadSelect.selectedIndex];
        if (!selectedOption || !selectedOption.value) {
            showToast('Pilih preset untuk dihapus.', 'warning');
            return;
        }

        if (!confirm(`Anda yakin ingin menghapus preset "${selectedOption.text}"?`)) {
            return;
        }

        try {
            const deleteUrl = jsData.deleteWatermarkPresetUrlTemplate.replace('0', selectedOption.value);
            const response = await fetch(deleteUrl, {
                method: 'POST',
                headers: { 'X-CSRFToken': csrfToken }
            });
            const data = await response.json();
            if (response.ok) {
                showToast(data.message, 'success');
                loadSelect.remove(loadSelect.selectedIndex);
                loadSelect.value = '';
                deleteBtn.disabled = true;
            } else {
                showToast(data.message || 'Gagal menghapus preset.', 'danger');
            }
        } catch (error) {
            showToast('Error jaringan saat menghapus preset.', 'danger');
        }
    });
    
    console.log('[WatermarkPresetManager] Initialized.');
}
