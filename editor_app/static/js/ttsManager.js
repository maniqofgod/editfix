// static/js/ttsManager.js
import { showToast } from './utils.js';

const MAX_CHARS_PER_BOX = 1000;
let previewAudio = null;
let currentVideoAnalysisContext = '';

function stopPreviewAudio() {
    if (previewAudio) {
        previewAudio.pause();
        previewAudio = null;
    }
    const previewBtn = document.getElementById('tts-preview-voice-button');
    if (previewBtn) {
        previewBtn.innerHTML = '<i class="bi bi-play-circle-fill"></i>';
        previewBtn.classList.remove('playing');
        previewBtn.disabled = false;
    }
}

function populateVideoAnalysisDropdown(elements) {
    const { videoAnalysisSelect, videoAnalysisButton } = elements;
    if (!videoAnalysisSelect) return;

    const sourceMediaItems = document.querySelectorAll('.source-media-item');
    const currentSelection = videoAnalysisSelect.value;

    videoAnalysisSelect.innerHTML = '<option value="">Pilih video sumber...</option>';
    let itemCount = 0;
    sourceMediaItems.forEach(item => {
        const status = item.dataset.statusExplicit;
        const filename = item.querySelector('label.form-check-label')?.title || item.dataset.filename;
        const smiId = item.dataset.smiId;

        if (filename && smiId && (status === 'uploaded' || status === 'success' || status === 'failed_processing')) {
            const option = new Option(filename, smiId);
            videoAnalysisSelect.add(option);
            itemCount++;
        }
    });

    if (Array.from(videoAnalysisSelect.options).some(opt => opt.value === currentSelection)) {
        videoAnalysisSelect.value = currentSelection;
    }

    if(videoAnalysisButton) {
        videoAnalysisButton.disabled = itemCount === 0;
    }
}

function populateExtractTextDropdown(elements) {
    const { extractAudioSelect, extractAudioButton } = elements;
    if (!extractAudioSelect) return;

    const sourceMediaItems = document.querySelectorAll('.source-media-item');
    const currentSelection = extractAudioSelect.value;

    extractAudioSelect.innerHTML = '<option value="">Pilih video sumber...</option>';
    let itemCount = 0;
    sourceMediaItems.forEach(item => {
        const status = item.dataset.statusExplicit;
        const filename = item.querySelector('label.form-check-label')?.title || item.dataset.filename;
        const smiId = item.dataset.smiId;

        if (filename && smiId && (status === 'uploaded' || status === 'success' || status === 'failed_processing')) {
            const option = new Option(filename, smiId);
            extractAudioSelect.add(option);
            itemCount++;
        }
    });

    if (Array.from(extractAudioSelect.options).some(opt => opt.value === currentSelection)) {
        extractAudioSelect.value = currentSelection;
    }

    if(extractAudioButton) {
        extractAudioButton.disabled = itemCount === 0;
    }
}

async function loadLanguages(elements, jsData) {
    const { ttsLanguageSelect } = elements;
    try {
        const response = await fetch(jsData.getTtsLanguagesUrl);
        if (!response.ok) throw new Error('Gagal memuat bahasa');
        const languages = await response.json();
        
        ttsLanguageSelect.innerHTML = '<option value="">Pilih Bahasa...</option>';
        languages.forEach(lang => {
            const option = new Option(lang.name, lang.code);
            if (lang.code === 'id') option.selected = true;
            ttsLanguageSelect.add(option);
        });
        ttsLanguageSelect.disabled = false;
        ttsLanguageSelect.dispatchEvent(new Event('change'));
    } catch (error) {
        console.error("Failed to load TTS languages:", error);
        showToast(error.message, 'danger');
    }
}

async function loadTtsVoices(languageCode, elements, jsData) {
    const { ttsVoiceSelect, ttsGenerateButton, ttsPreviewVoiceButton } = elements;
    
    ttsVoiceSelect.disabled = true;
    // ttsGenerateButton.disabled = true; // Re-enable generate button logic later
    ttsPreviewVoiceButton.disabled = true;
    ttsVoiceSelect.innerHTML = '<option value="">Memuat suara...</option>';

    try {
        const response = await fetch(`${jsData.getTtsVoicesUrl}?language_code=${languageCode}`);
        if (!response.ok) throw new Error('Gagal memuat suara');
        const voices = await response.json();

        ttsVoiceSelect.innerHTML = '<option value="">Pilih Suara...</option>';
        voices.forEach(voice => {
            const option = new Option(voice.display_name, voice.name);
            ttsVoiceSelect.add(option);
        });
        ttsVoiceSelect.disabled = false;
    } catch (error) {
        console.error("Failed to load TTS voices:", error);
        showToast(error.message, 'danger');
    }
}

function updateTotalCharCount(elements) {
    const { ttsInputsContainer, ttsTotalCharCounter } = elements;
    const textareas = ttsInputsContainer.querySelectorAll('.tts-text-input');
    let totalChars = 0;
    textareas.forEach(area => {
        totalChars += area.value.length;
    });
    ttsTotalCharCounter.textContent = `Total Karakter: ${totalChars}`;
}

function addTtsTextbox(elements, text = '', focus = false) {
    const { ttsInputsContainer, ttsInputTemplate } = elements;
    const newTextbox = ttsInputTemplate.content.cloneNode(true);
    const textarea = newTextbox.querySelector('.tts-text-input');
    const charCounter = newTextbox.querySelector('.tts-char-counter');
    const removeButton = newTextbox.querySelector('.remove-tts-textbox-button');

    textarea.value = text;

    const updateLocalCount = () => {
        const len = textarea.value.length;
        charCounter.textContent = `${len} / ${MAX_CHARS_PER_BOX}`;
        updateTotalCharCount(elements);
    };

    textarea.addEventListener('input', () => {
        updateLocalCount();
        // Auto-split logic can be added here if desired
    });

    removeButton.addEventListener('click', () => {
        if (ttsInputsContainer.querySelectorAll('.tts-input-group').length > 1) {
            removeButton.closest('.tts-input-group').remove();
            updateTotalCharCount(elements);
        } else {
            showToast("Tidak dapat menghapus kolom teks terakhir.", "warning");
        }
    });

    ttsInputsContainer.appendChild(newTextbox);
    updateLocalCount();
    if (focus) {
        textarea.focus();
    }
}

function splitTextAndPopulate(text, elements) {
    const { ttsInputsContainer } = elements;
    // Clear existing textboxes
    ttsInputsContainer.innerHTML = '';

    if (!text) {
        addTtsTextbox(elements, ''); // Add one empty box if text is empty
        return;
    }

    let remainingText = text.trim();
    while (remainingText.length > 0) {
        if (remainingText.length <= MAX_CHARS_PER_BOX) {
            addTtsTextbox(elements, remainingText);
            break;
        }

        let chunk = remainingText.substring(0, MAX_CHARS_PER_BOX);
        let lastSpace = chunk.lastIndexOf(' ');
        let lastPeriod = chunk.lastIndexOf('.');
        let splitIndex = Math.max(lastSpace, lastPeriod);

        if (splitIndex <= 0) { // No good split point found, hard split
            splitIndex = MAX_CHARS_PER_BOX;
        }
        
        chunk = remainingText.substring(0, splitIndex + 1);
        addTtsTextbox(elements, chunk);
        remainingText = remainingText.substring(splitIndex + 1).trim();
    }
    updateTotalCharCount(elements);
}


async function handleGenerateClick(elements, jsData) {
    const { 
        ttsVoiceSelect, ttsLanguageSelect, ttsGenerateButton, ttsLoadingSpinner, 
        ttsStatusMessage, editorForm, sharedAudioLibrarySelector, ttsInputsContainer
    } = elements;

    const voice = ttsVoiceSelect.value;
    const langCode = ttsLanguageSelect.value;
    const texts = Array.from(ttsInputsContainer.querySelectorAll('.tts-text-input'))
                       .map(ta => ta.value.trim())
                       .filter(text => text.length > 0);

    if (!voice || !langCode) {
        showToast("Bahasa dan suara wajib diisi.", "warning");
        return;
    }
    if (texts.length === 0) {
        showToast("Tidak ada teks untuk dibuat menjadi audio.", "warning");
        return;
    }

    ttsGenerateButton.disabled = true;
    ttsLoadingSpinner.classList.remove('d-none');
    ttsStatusMessage.textContent = `Menggabungkan ${texts.length} bagian teks dan membuat audio...`;
    ttsStatusMessage.className = 'ms-3 small text-muted';

    try {
        const csrfToken = editorForm.querySelector('input[name="csrf_token"]')?.value || '';
        // Note: The URL will need to be updated to a new endpoint
        const response = await fetch(jsData.generateAndCombineTtsUrl, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
            body: JSON.stringify({ texts: texts, voice: voice, language_code: langCode })
        });

        const result = await response.json();
        if (!response.ok) throw new Error(result.error || 'Unknown server error');

        ttsStatusMessage.textContent = 'Audio gabungan berhasil dibuat!';
        ttsStatusMessage.className = 'ms-3 small text-success';
        showToast('Audio gabungan telah ditambahkan ke Pustaka Media.', 'success');

        if (sharedAudioLibrarySelector) {
            const newOption = new Option(result.media_item.display_name, result.media_item.id);
            newOption.dataset.path = result.media_item.effective_url;
            sharedAudioLibrarySelector.add(newOption, 1);
        }
        
        // Clear textboxes after generation
        ttsInputsContainer.innerHTML = '';
        addTtsTextbox(elements, '');

    } catch (error) {
        console.error("Combined TTS Generation failed:", error);
        ttsStatusMessage.textContent = `Error: ${error.message}`;
        ttsStatusMessage.className = 'ms-3 small text-danger';
    } finally {
        ttsGenerateButton.disabled = false;
        ttsLoadingSpinner.classList.add('d-none');
    }
}

export function initializeTtsManager(elements, jsData) {
    const {
        ttsGenerateButton, videoAnalysisSelect, videoAnalysisButton, videoAnalysisSpinner,
        videoAnalysisResult, aiChatContainer, aiChatInput, aiChatSendButton,
        ttsLanguageSelect, ttsVoiceSelect, ttsPreviewVoiceButton, addTtsTextboxButton,
        extractAudioSelect, extractAudioButton, extractAudioSpinner, extractAudioResult
    } = elements;
    
    let scrubTerms = [];

    async function loadScrubTerms() {
        try {
            const response = await fetch(jsData.getScrubTermsUrl);
            if (response.ok) {
                scrubTerms = await response.json();
                console.log(`[TtsManager] Loaded ${scrubTerms.length} scrub terms.`);
            }
        } catch (error) {
            console.error("Failed to load scrub terms:", error);
        }
    }

    loadLanguages(elements, jsData);
    loadScrubTerms();
    
    ttsLanguageSelect.addEventListener('change', () => {
        const langCode = ttsLanguageSelect.value;
        if (langCode) loadTtsVoices(langCode, elements, jsData);
    });

    ttsVoiceSelect.addEventListener('change', () => {
        const hasValue = !!ttsVoiceSelect.value;
        ttsGenerateButton.disabled = !hasValue;
        ttsPreviewVoiceButton.disabled = !hasValue;
    });

    addTtsTextboxButton.addEventListener('click', () => addTtsTextbox(elements, '', true));

    ttsPreviewVoiceButton.addEventListener('click', async () => {
        const voiceName = ttsVoiceSelect.value;
        const langCode = ttsLanguageSelect.value;
        if (!voiceName || !langCode) return;

        if (previewAudio && !previewAudio.paused) {
            stopPreviewAudio();
            return;
        }
        stopPreviewAudio();
        
        ttsPreviewVoiceButton.disabled = true;
        ttsPreviewVoiceButton.innerHTML = '<span class="spinner-border spinner-border-sm"></span>';
        
        try {
            const csrfToken = elements.editorForm.querySelector('input[name="csrf_token"]')?.value || '';
            const response = await fetch(jsData.previewTtsUrl, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
                body: JSON.stringify({ voice_name: voiceName, language_code: langCode }),
            });

            if (!response.ok) {
                const errorResult = await response.json().catch(() => ({error: 'Gagal membuat preview.'}));
                throw new Error(errorResult.error);
            }

            const audioBlob = await response.blob();
            const audioUrl = URL.createObjectURL(audioBlob);
            previewAudio = new Audio(audioUrl);
            
            ttsPreviewVoiceButton.innerHTML = '<i class="bi bi-stop-circle-fill"></i>';
            ttsPreviewVoiceButton.classList.add('playing');
            ttsPreviewVoiceButton.disabled = false;

            previewAudio.play();
            previewAudio.onended = stopPreviewAudio;
            previewAudio.onerror = () => {
                showToast("Gagal memutar file preview.", "danger");
                stopPreviewAudio();
            };

        } catch (error) {
            showToast(error.message, 'danger');
            stopPreviewAudio();
        }
    });

    ttsGenerateButton.addEventListener('click', () => handleGenerateClick(elements, jsData));

    videoAnalysisSelect.addEventListener('change', () => {
        videoAnalysisButton.disabled = !videoAnalysisSelect.value;
    });

    extractAudioSelect.addEventListener('change', () => {
        extractAudioButton.disabled = !extractAudioSelect.value;
    });

    extractAudioButton.addEventListener('click', async () => {
        const smiId = extractAudioSelect.value;
        if (!smiId) {
            showToast("Pilih video untuk extract audio.", "warning");
            return;
        }

        extractAudioButton.disabled = true;
        extractAudioSpinner.classList.remove('d-none');
        extractAudioResult.classList.add('d-none');
        extractAudioResult.textContent = '';

        try {
            const csrfToken = elements.editorForm.querySelector('input[name="csrf_token"]')?.value || '';
            const response = await fetch(jsData.extractAudioFromVideoUrl, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
                body: JSON.stringify({ source_media_id: smiId })
            });
            const result = await response.json();
            if (!response.ok) throw new Error(result.error || 'Gagal extract audio dari video.');

            const transcribedText = result.transcribed_text;
            extractAudioResult.innerHTML = `Audio berhasil diextract dan ditranscribe. Teks ditambahkan ke kolom input: <strong>${transcribedText.substring(0, 50)}${transcribedText.length > 50 ? '...' : ''}</strong>`;
            extractAudioResult.classList.remove('d-none');
            showToast('Audio berhasil diextract dan ditranscribe menjadi teks.', 'success');

            // Add the transcribed text to the TTS input
            if (transcribedText) {
                splitTextAndPopulate(transcribedText, elements);
            }

        } catch (error) {
            showToast(error.message, 'danger');
        } finally {
            extractAudioButton.disabled = false;
            extractAudioSpinner.classList.add('d-none');
        }
    });

    videoAnalysisButton.addEventListener('click', async () => {
        const smiId = elements.videoAnalysisSelect.value;
        if (!smiId) {
            showToast("Pilih video untuk dianalisis.", "warning");
            return;
        }

        elements.videoAnalysisButton.disabled = true;
        elements.videoAnalysisSpinner.classList.remove('d-none');
        elements.videoAnalysisResult.classList.add('d-none');
        elements.videoAnalysisResult.textContent = '';

        const deepAnalysis = elements.deepAnalysisCheckbox.checked;
        const requestBody = {
            source_media_id: smiId,
            deep_analysis: deepAnalysis
        };

        try {
            const csrfToken = elements.editorForm.querySelector('input[name="csrf_token"]')?.value || '';
            const response = await fetch(jsData.analyzeVideoUrl, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
                body: JSON.stringify(requestBody)
            });
            const result = await response.json();
            if (!response.ok) throw new Error(result.error || 'Gagal menganalisis video.');

            elements.videoAnalysisResult.innerHTML = `<span>${result.response}</span><button class="btn btn-sm btn-link use-script-btn">Gunakan Skrip Ini</button>`;
            elements.videoAnalysisResult.classList.remove('d-none');
            
            currentVideoAnalysisContext = result.response;
            const toastMessage = deepAnalysis ? "Analisis video mendalam selesai." : "Analisis judul video selesai.";
            showToast(toastMessage, "info");

        } catch (error) {
            showToast(error.message, 'danger');
        } finally {
            elements.videoAnalysisButton.disabled = false;
            elements.videoAnalysisSpinner.classList.add('d-none');
        }
    });
    
    const useScriptHandler = (e) => {
        if (e.target.classList.contains('use-script-btn')) {
            let fullText = e.target.previousElementSibling.textContent;
            
            // Membersihkan teks dari deskripsi suara dan timestamp
            let cleanedText = fullText
                .replace(/\(.*\)/g, '')      // Hapus (teks dalam kurung)
                .replace(/\*\*.*?\(\d+-\d+ detik\):?\*\*/g, '') // Hapus **Intro (0-5 detik):**
                .replace(/\[.*?\]/g, '')      // Hapus [teks dalam kurung siku]
                .replace(/\n/g, ' ')         // Ganti baris baru dengan spasi
                .replace(/\s+/g, ' ')        // Ganti spasi ganda dengan tunggal
                .trim();

            // Terapkan daftar scrub kustom dari admin
            if (scrubTerms.length > 0) {
                const scrubRegex = new RegExp(scrubTerms.map(item => item.replace(/[-\/\\^$*+?.()|[\]{}]/g, '\\$&')).join('|'), 'gi');
                cleanedText = cleanedText.replace(scrubRegex, '');
            }

            splitTextAndPopulate(cleanedText, elements);
            showToast("Skrip telah dibersihkan dan disalin ke dalam kolom teks.", "success");
        }
    };

    videoAnalysisResult.addEventListener('click', useScriptHandler);
    aiChatContainer.addEventListener('click', useScriptHandler);

    function addChatMessage(message, sender = 'ai') {
        const messageDiv = document.createElement('div');
        messageDiv.className = `ai-chat-message ${sender}`;
        messageDiv.innerHTML = `<span>${message}</span>`;
        if (sender === 'ai') {
            messageDiv.innerHTML += `<button class="btn btn-sm btn-link use-script-btn">Gunakan Skrip Ini</button>`;
        }
        aiChatContainer.appendChild(messageDiv);
        aiChatContainer.scrollTop = aiChatContainer.scrollHeight;
    }

    aiChatSendButton.addEventListener('click', async () => {
        let prompt = aiChatInput.value.trim();
        if (!prompt) return;

        addChatMessage(prompt, 'user');
        aiChatInput.value = '';
        aiChatSendButton.disabled = true;

        if (currentVideoAnalysisContext) {
            prompt = `Berdasarkan konteks analisis video berikut: "${currentVideoAnalysisContext}".\n\nPermintaan saya adalah: "${prompt}"`;
        }

        try {
            const csrfToken = elements.editorForm.querySelector('input[name="csrf_token"]')?.value || '';
            const response = await fetch(jsData.geminiChatUrl, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
                body: JSON.stringify({ prompt: prompt })
            });
            const result = await response.json();
            if (!response.ok) throw new Error(result.error || 'Gagal mendapatkan respon dari AI.');
            
            addChatMessage(result.response, 'ai');

        } catch (error) {
            addChatMessage(`Error: ${error.message}`, 'ai text-danger');
        } finally {
            aiChatSendButton.disabled = false;
        }
    });
    
    document.addEventListener('sourceMediaUpdated', () => {
        populateVideoAnalysisDropdown(elements);
        populateExtractTextDropdown(elements);
    });

    populateVideoAnalysisDropdown(elements);
    populateExtractTextDropdown(elements);
    addTtsTextbox(elements, ''); // Add the first empty textbox on init
    console.log("[TtsManager] Initialized with multi-box support.");
}
