# Kaynak kontrolü · Araştırma prototipi

Bu özellik [AI Engineering Hub](https://github.com/patchy631/ai-engineering-hub/tree/main/simple-rag-workflow) örneğindeki belge bulma ve kaynakla sınırlı yanıt yaklaşımından esinlenir. Bu sürüm Python ile sözcük eşleşmesi kullanır. Ollama, LlamaIndex ve model indirme gerekmez. Bağlantılar isteğe bağlıdır.

## Kullanım

1. Projenin mevcut Python ortamında `streamlit run app.py` çalıştırın. “PubMed Literatür Taraması” sekmesinde İngilizce bir konu arayın. Hasta bilgisi girmeyin.
2. “Kaynak Kontrolü” sekmesinde kayıtları yeniden kontrol edin. İlk üç adayın PMID, başlık ve varsa DOI bilgileri tekrar sorgulanır. Eksik DOI doğrulanmış sayılmaz. Geri çekme işaretli, doğrulanamayan ve uygun özet parçası olmayan kayıtlar dışarıda kalır. Bu adım NCBI bağlantısı gerektirir.
3. Ortak metni inceleyin. Elle kullanımda metni seçtiğiniz sohbetlere kopyalayın ve JSON yanıtlarını ayrı alanlara yapıştırın. Yalnızca sağlayıcı adı yazılması yanıtın kökenini kanıtlamaz.
4. API ile kullanımda seçtiğiniz sağlayıcılara aynı parçalar iletilir. İzin kutusu ve gönderim düğmesi gereklidir. Sorgu ve başka modelin çıktısı pakete eklenmez. Bu seçim mevcut OpenAI ayarlarından bağımsızdır. Son karşılaştırma öncekini değiştirir. Gerekirse önce JSON kaydını indirin.
5. Her yorumu orijinal makaleyle okuyun. Aynı PMID ve tam parça eşleşmesi yalnızca alıntıyı doğrular. Yanlış çeviri, eksik bağlam, desteklenmeyen iddia veya yanlış sayı kalabilir. Kayıtlar otomatik olarak ana rapora girmez. Klinik kararlarda kullanmayın.

## İsteğe bağlı sunucu ayarı

Varsayılan durum kapalıdır. Yalnızca erişimi sınırlandırılmış bir uygulamada sunucu yöneticisi, ilgili ortam değişkenlerini gizli ayarlar üzerinden tanımlar. Açık bir uygulamada diğer kullanıcılar da hesabın kotasını tüketebilir. Anahtarları Git, form veya sohbete koymayın. Web aboneliği ile API bağlantısı ayrı ayrı kontrol edilir. Ücret ve veri saklama koşullarını sağlayıcıdan doğrulayın.

| Sağlayıcı | Gizli ortam değişkeni | Modeli değiştirmek için | Belge |
| --- | --- | --- | --- |
| Grok | XAI_API_KEY | XAI_MODEL | [Responses](https://docs.x.ai/developers/quickstart) |
| Gemini | GEMINI_API_KEY | GEMINI_MODEL | [Interactions](https://ai.google.dev/gemini-api/docs/interactions) |
| Claude | ANTHROPIC_API_KEY | ANTHROPIC_MODEL | [Messages](https://platform.claude.com/docs/en/build-with-claude/working-with-messages) |

Sunucu anahtarı bulunan sağlayıcılar için ayrıca `MRAI_ENABLE_REVIEW=1` ayarlayıp süreci yeniden başlatın. Kapatmak için bu değişkeni kaldırıp yeniden başlatın. Model adları kullanıcı hesabında erişilebilir olmalıdır. Bağlantı hatasında sonuç üretilmez, başka sağlayıcıya geçilmez. Grok ve Gemini isteklerinde store=false kullanılır. Bu seçenek hiçbir kaydın tutulmadığını garanti etmez.

## Kontrol

`python -m pytest -q tests/test_source_review.py` kayıtlı PubMed örnekleri ve taklit servis yanıtlarıyla çalışır. Gerçek hesapları sınamaz. Canlı denemede kişisel veri içermeyen bir konu, bir sağlayıcı ve tek çağrıyla başlayın. Dönüşü ve hesap kullanımını kontrol edin.

## Öğrenme deneyi

Aynı sorgudan bir kaynak seçin. Alıntıyı değiştirmeden denetleyin, sonra yalnızca bir işaret değiştirin. Son olarak alıntıyı koruyup Türkçe yorumu tersine çevirin. Son denemede programın neden alıntıyı kabul ettiğini açıklayın. [Öğrenme yol haritası](https://github.com/patchy631/ai-engineering-hub/tree/main/ai-engineering-roadmap)
