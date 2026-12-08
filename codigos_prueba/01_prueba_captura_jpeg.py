import camera
camera.init(0, format=camera.JPEG, fb_location=camera.PSRAM)
foto = camera.capture()
with open("foto.jpg", "wb") as f:
    f.write(foto)
camera.deinit()
