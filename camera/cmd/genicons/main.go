package main

import (
	"os"

	"dalewood.farm/cameras/internal/icon"
)

func main() {
	b, err := icon.PNG(192)
	if err != nil {
		panic(err)
	}
	if err := os.WriteFile(os.Args[1], b, 0o644); err != nil {
		panic(err)
	}
}
