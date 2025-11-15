// static/js/editor.js
// Orkestrator utama untuk UI editor.

import { initializeUiController } from './uiController.js';
import { initializePresetManager } from './presetManager.js';
import { initializeSourceMediaManager } from './sourceMediaManager.js';
import { initializeAudioManager } from './audioManager.js';
import { initializeTtsManager } from './ttsManager.js';
import { initializeTaskManager } from './taskManager.js';
import { initializeWatermarkPresetManager } from './watermarkPresetManager.js';
import { showToast } from './utils.js';
import { initializeWatermarkEffects } from './watermarkEffects.js';
import { loadGoogleFonts, styleGoogleFontDropdown, createFontPreview } from './googleFontsIntegration.js';

document.addEventListener('DOMContentLoaded', function() {
    console.log("[Editor.js] DOM fully loaded and parsed.");

    const jsDataElement = document.getElementById('js-data');
    if (!jsDataElement) {
        showToast("Fatal Error: Main UI configuration element is missing.", "danger", 30000);
        return;
    }
    
    const editorFormElement = document.getElementById('editor-form');
    if (!editorFormElement) {
        showToast("Fatal Error: Main editor form component is missing.", "danger", 30000);
        return; 
    }

    // Kumpulkan SEMUA referensi elemen DOM yang mungkin dibutuhkan di awal.
    const elements = {
        jsData: { ...jsDataElement.dataset },
        editorForm: editorFormElement,
        processVideoButton: document.getElementById('process-btn'),
        tasksStatusContainer: document.getElementById('tasks-container'),
        globalStatusArea: document.getElementById('status-area'),
        
        // Source Media
        ajaxVideoUploadInput: document.getElementById('video-files-input-ajax'),
        sourceMediaItemsListContainer: document.getElementById('source-media-list-container'),
        sourceMediaItemHtmlTemplate: document.getElementById('source-media-item-template'),
        uploadProgressDisplayArea: document.getElementById('upload-progress-area'),
        uploadFilenameTextProgress: document.getElementById('upload-filename-progress'),
        uploadProgressBarElement: document.getElementById('upload-progressbar'),
        sourceMediaFilterInputElement: document.getElementById('source_media_filter_input'),
        
        // Video Preview Modal
        videoPreviewModalBootstrapEl: document.getElementById('videoPreviewModal'),
        videoPlayerInModal: document.getElementById('videoPreviewPlayer'),
        videoPreviewModalLabelTitle: document.getElementById('videoPreviewModalLabel'),
        
        // Presets
        savePresetActionButton: document.getElementById('save-preset-btn'),
        loadPresetActionButton: document.getElementById('load-preset-btn'),
        deletePresetActionButton: document.getElementById('delete-preset-btn'),
        newPresetNameInputField: document.getElementById('new-preset-name'),
        presetSelectorDropdown: document.getElementById('preset-select'),
        
        // Visuals Tab
        titleFontFamilySelector: document.getElementById('title-font-family-select'),
        watermarkFontFamilySelector: document.getElementById('watermark-font-family-select'),
        watermarkFontPreviewArea: document.getElementById('watermark-font-preview'),
        captionFontFamilySelector: document.getElementById('caption-font-family-select'),
        overlayImageSelector: editorFormElement.elements['overlay_image_id'],
        watermarkImageSelector: editorFormElement.elements['watermark_image_id'],
        splitScreenAssignmentUI: document.getElementById('split-screen-assignment-ui'),
        splitVideo1Assignment: document.getElementById('split-video-1-assignment'),
        splitVideo2Assignment: document.getElementById('split-video-2-assignment'),
        leftHiddenInput: document.getElementById('split_video_left_hidden_input'),
        rightHiddenInput: document.getElementById('split_video_right_hidden_input'),
        
        // Audio Tab
        soundcloudSearchQueryInput: document.getElementById('soundcloud-query-input'),
        soundcloudSearchActionButton: document.getElementById('soundcloud-search-action-button'),
        soundcloudSelectedTrackDisplay: document.getElementById('soundcloud-selected-track-info-display'),
        previewSharedLibraryAudioButton: document.getElementById('preview_library_audio_btn'),
        hiddenSoundcloudUrlInput: editorFormElement.elements['soundcloud_url'],
        sharedAudioLibrarySelector: editorFormElement.elements['shared_audio_id'],
        audioTrimStart: editorFormElement.elements['audio_trim_start'],
        audioTrimEnd: editorFormElement.elements['audio_trim_end'],
        
        // TTS Tab
        ttsLanguageSelect: document.getElementById('tts-language-select'),
        ttsVoiceSelect: document.getElementById('tts-voice-select'),
        ttsPreviewVoiceButton: document.getElementById('tts-preview-voice-button'),
        ttsInputsContainer: document.getElementById('tts-text-inputs-container'),
        ttsInputTemplate: document.getElementById('tts-input-template'),
        addTtsTextboxButton: document.getElementById('add-tts-textbox-button'),
        ttsTotalCharCounter: document.getElementById('tts-total-char-counter'),
        ttsGenerateButton: document.getElementById('tts-generate-button'),
        ttsLoadingSpinner: document.getElementById('tts-loading-spinner'),
        ttsStatusMessage: document.getElementById('tts-status-message'),
        videoAnalysisSelect: document.getElementById('video-analysis-select'),
        videoAnalysisButton: document.getElementById('video-analysis-button'),
        videoAnalysisSpinner: document.getElementById('video-analysis-spinner'),
        videoAnalysisResult: document.getElementById('video-analysis-result'),
        extractAudioSelect: document.getElementById('extract-audio-select'),
        extractAudioButton: document.getElementById('extract-audio-button'),
        extractAudioSpinner: document.getElementById('extract-audio-spinner'),
        extractAudioResult: document.getElementById('extract-audio-result'),
        deepAnalysisCheckbox: document.getElementById('deep-analysis-checkbox'),
        aiChatContainer: document.getElementById('ai-chat-container'),
        aiChatInput: document.getElementById('ai-chat-input'),
        aiChatSendButton: document.getElementById('ai-chat-send-button'),

        // SoundCloud Modal
        soundcloudResultsModalBootstrapEl: document.getElementById('soundcloud-search-results-modal'),
        soundcloudResultsModalBodyContent: document.getElementById('soundcloud-search-results-body-content'),
        soundcloudResultItemHtmlTemplate: document.getElementById('soundcloud-result-item-template'),
        scSearchPreviousPageButton: document.getElementById('soundcloud-search-prev-page-button'),
        scSearchNextPageButton: document.getElementById('soundcloud-search-next-page-button'),
        scSearchCurrentPageNumberDisplay: document.getElementById('soundcloud-search-current-page-number'),

        // UI Lainnya
        aiOutputModeSelector: document.getElementById('ai_output_mode_select_id'),
    };
    
    let audioManagerInitialized = false;
    let ttsManagerInitialized = false;
    let visualsManagerInitialized = false;

    function initializeAudioManagerOnce() {
        if (audioManagerInitialized) return;
        if (!elements.soundcloudSearchActionButton) {
            console.warn("[Editor.js] Audio Manager elements not ready, skipping initialization.");
            return;
        }
        initializeAudioManager(elements, elements.jsData);
        audioManagerInitialized = true;
    }

    function initializeTtsManagerOnce() {
        if (ttsManagerInitialized) return;
        if (!elements.ttsGenerateButton) {
            console.warn("[Editor.js] TTS Manager elements not ready, skipping initialization.");
            return;
        }
        initializeTtsManager(elements, elements.jsData);
        ttsManagerInitialized = true;
    }
    
    async function initializeVisualsManagerOnce() {
        if (visualsManagerInitialized) return;
        if (!elements.titleFontFamilySelector) {
            console.warn("[Editor.js] Visuals Manager elements not ready, skipping initialization.");
            return;
        }
        
        // Populate image libraries
        try {
            const watermarkImages = JSON.parse(elements.jsData.watermarkImages || '[]');
            const selectors = [elements.watermarkImageSelector, elements.overlayImageSelector];
            
            selectors.forEach(selector => {
                if (selector) {
                    watermarkImages.forEach(image => {
                        selector.add(new Option(image.display_name, image.id));
                    });
                }
            });
        } catch (e) {
            console.error("Failed to parse or populate watermark images:", e);
        }

        // Populate font libraries
        try {
            const response = await fetch(elements.jsData.getFontsUrl);
            if (!response.ok) throw new Error('Failed to fetch font list from server.');
            const fonts = await response.json();
            await loadGoogleFonts(fonts);
            
            [elements.titleFontFamilySelector, elements.watermarkFontFamilySelector, elements.captionFontFamilySelector].forEach(selectEl => {
                if (selectEl) {
                    const currentVal = selectEl.value;
                    selectEl.innerHTML = '';
                    fonts.forEach(font => {
                        const option = new Option(font.family, font.family);
                        option.style.fontFamily = `"${font.family}", ${font.category || 'sans-serif'}`;
                        selectEl.add(option);
                    });
                    selectEl.value = currentVal || (fonts.length > 0 ? fonts[0].family : 'Arial');
                    styleGoogleFontDropdown(selectEl, fonts);
                }
            });
            
            if (elements.watermarkFontFamilySelector) {
                createFontPreview(elements.watermarkFontFamilySelector, elements.watermarkFontPreviewArea, fonts);
                elements.watermarkFontFamilySelector.addEventListener('change', () => {
                    createFontPreview(elements.watermarkFontFamilySelector, elements.watermarkFontPreviewArea, fonts);
                });
            }
        } catch (error) {
            console.error("[Editor.js] Failed to load or process font list:", error);
            showToast('Gagal memuat daftar font.', 'warning');
        }
        
        initializeWatermarkPresetManager(elements, elements.jsData);
        visualsManagerInitialized = true;
    }
    
    console.log("[Editor.js] Initializing core modules...");
    initializeUiController(elements);
    initializePresetManager(elements, elements.jsData);
    initializeSourceMediaManager(elements, elements.jsData);
    
    const storedTasks = JSON.parse(localStorage.getItem('activeVideoProcessingTasks') || '{}');
    if (Object.keys(storedTasks).length > 0) {
        elements.globalStatusArea.style.display = 'block';
    }
    
    initializeTaskManager(elements, elements.jsData);
    initializeWatermarkEffects();

    const editorTabs = document.getElementById('editorTabs');
    if (editorTabs) {
        const tabActivationHandler = (activeTabId) => {
            if (activeTabId === '#tab-audio') {
                initializeAudioManagerOnce();
            } else if (activeTabId === '#tab-tts') {
                initializeTtsManagerOnce();
            } else if (activeTabId === '#tab-visuals') {
                initializeVisualsManagerOnce();
            }
        };

        editorTabs.addEventListener('shown.bs.tab', event => {
            tabActivationHandler(event.target.getAttribute('data-bs-target'));
        });

        const activeTabOnInit = editorTabs.querySelector('.nav-link.active');
        if (activeTabOnInit) {
            setTimeout(() => tabActivationHandler(activeTabOnInit.getAttribute('data-bs-target')), 50);
        }
    } else {
        console.error("[Editor.js] Editor tabs navigation element not found.");
    }

    console.log("%c[Editor.js] Main script initialization complete.", "font-weight: bold; font-size: 1.1em;");

    // Listen for custom event to update split screen UI
    document.addEventListener('sourceSelectionChanged', async () => {
        const { updateSplitScreenUI } = await import('./uiController.js');
        const outputModeSelect = editorFormElement.querySelector('[name="ai_output_mode"]');
        if (outputModeSelect && outputModeSelect.value === 'split_screen_overlay') {
            updateSplitScreenUI(elements);
        }
    });

    // Hard-Reset Button Logic
    const resetButton = document.getElementById('hard-reset-button');
    if(resetButton) {
        resetButton.addEventListener('click', (e) => {
            e.preventDefault();
            if (confirm('Anda yakin ingin membersihkan cache dan me-reset status tugas? \n\nIni akan menghapus semua status proses yang tersangkut dari tampilan Anda, tetapi tidak akan menghapus file atau riwayat pekerjaan dari server.')) {
                try {
                    localStorage.removeItem('activeVideoProcessingTasks');
                    localStorage.removeItem('combineJobSmiMap');
                    showToast('Cache berhasil dibersihkan. Halaman akan dimuat ulang.', 'success');
                    setTimeout(() => {
                        window.location.reload();
                    }, 1500);
                } catch (err) {
                    showToast('Gagal membersihkan cache.', 'danger');
                    console.error('Error clearing localStorage:', err);
                }
            }
        });
    }
});
