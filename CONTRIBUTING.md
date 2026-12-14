# Katkıda Bulunma Rehberi (Contributing)

**Social Studio** projesine katkıda bulunmak istediğiniz için teşekkürler!

## Nasıl Katkıda Bulunabilirsiniz?

1. Bu repoyu **Fork** edin.
2. Yeni bir branch oluşturun:
   ```bash
   git checkout -b feat/yeni-ozellik
   ```
3. Değişikliklerinizi yapın ve yerel olarak test edin:
   ```bash
   python app.py --no-browser
   ```
4. Anlamlı bir commit mesajı ile kaydedin:
   ```bash
   git commit -m "feat: yeni özellik açıklaması"
   ```
5. Branch'inizi kendi fork'unuza gönderin (`git push origin feat/yeni-ozellik`) ve bir **Pull Request** açın.

## Hata Bildirimi & Özellik İstekleri

- Hata bulursanız lütfen **Bug Report** şablonunu kullanarak yeni bir Issue açın.
- Yeni bir özellik fikriniz varsa **Feature Request** şablonunu kullanın.

## Kurallar

- Kişisel veri, çerez (`cookies.txt`) veya yerel veritabanı (`data/*.db`) dosyalarını commit etmeyin.
- Kod değişikliklerinde mevcut mimariyi ve temiz kod standartlarını koruyun.
