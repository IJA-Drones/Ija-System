package br.com.ijadrones.larvascan;

import java.awt.image.BufferedImage;
import java.io.IOException;
import java.nio.file.Path;
import java.util.Locale;
import java.util.zip.ZipFile;
import javax.imageio.ImageIO;

/** Desktop bench for private, external foto01.jpg through foto09.jpg. Never print OCR text. */
public final class FleetBench {
    private static final int PHOTOS=9;

    // Approximate annotated locations in the original 1200 x 1600 parking-lot photograph.
    // Used only to label the report, never to choose or modify a detection.
    private static String parkedVehicle(Detector.Box box) {
        float x=600*(box.left+box.right),y=800*(box.top+box.bottom);
        String location="outro";
        if(y>=470 && y<=750) {
            if(x>=135 && x<365) location="Renault-esquerda";
            else if(x>=365 && x<532) location="Hilux-meio";
            else if(x>=532 && x<=705) location="Hilux-direita";
        }
        if(x>=1020 && y>=640 && y<=900) location="VW-parcial";
        return String.format(Locale.ROOT,"%s centro=(%.0f,%.0f)",location,x,y);
    }

    private static String outcome(int result) {
        return switch(result) {
            case VehicleVision.MATCH -> "MATCH";
            case VehicleVision.POSSIBLE -> "POSSIBLE";
            case VehicleVision.UNKNOWN -> "SEM_RECONHECIMENTO";
            default -> throw new IllegalStateException("Resultado de frota inesperado");
        };
    }

    public static void main(String[] args) throws Exception {
        if(args.length!=2) throw new IllegalArgumentException("Uso: FleetBench arquivo.apk pasta-de-fotos");
        Path directory=Path.of(args[1]);
        int nBoxes=0,nSkipped=0,nMatch=0,nPossible=0,nUnknown=0;
        int photoMatch=0,photoPossible=0;
        try(ZipFile apk=new ZipFile(args[0]);
            Detector detector=new Detector(VehicleBench.read(apk,"pessoas.onnx"),Detector.CARS,.27f);
            VehicleVision vision=new VehicleVision(name->VehicleBench.read(apk,"veiculos/"+name),true)) {
            for(int number=1;number<=PHOTOS;number++) {
                String file=String.format(Locale.ROOT,"foto%02d.jpg",number);
                BufferedImage image=ImageIO.read(directory.resolve(file).toFile());
                if(image==null) throw new IOException("JPEG inválido em "+file);
                BufferedImage frame=VehicleBench.limit(image,1280,1250000);
                var boxes=VehicleBench.candidates(detector,frame);
                int skipped=0,matched=0,possible=0,unknown=0;
                for(Detector.Box box:boxes) {
                    if(box.kind!=Detector.CAR_BOX) throw new IllegalStateException("Classe inesperada em Carros");
                    BufferedImage crop=VehicleBench.crop(frame,box);
                    String status;
                    if(crop.getWidth()<64 || crop.getHeight()<40) {
                        skipped++;
                        status="RECORTE_PEQUENO";
                    } else {
                        var result=vision.analyze(VehicleBench.pixels(crop),crop.getWidth(),crop.getHeight());
                        status=outcome(result.company);
                        if(result.company==VehicleVision.MATCH) matched++;
                        else if(result.company==VehicleVision.POSSIBLE) possible++;
                        else unknown++;
                    }
                    if(number==4) System.out.printf(Locale.ROOT,"  %s %s %dx%d %s%n",
                            file,parkedVehicle(box),crop.getWidth(),crop.getHeight(),status);
                }
                int best=matched>0?VehicleVision.MATCH:possible>0?VehicleVision.POSSIBLE:VehicleVision.UNKNOWN;
                System.out.printf(Locale.ROOT,"%s %s caixas=%d pequenos=%d MATCH=%d POSSIBLE=%d sem=%d%n",
                        file,outcome(best),boxes.size(),skipped,matched,possible,unknown);
                nBoxes+=boxes.size(); nSkipped+=skipped; nMatch+=matched; nPossible+=possible; nUnknown+=unknown;
                if(matched>0) photoMatch++;
                else if(possible>0) photoPossible++;
            }
        }
        System.out.printf(Locale.ROOT,"Fotos=%d MATCH=%d POSSIBLE=%d sem=%d%n",
                PHOTOS,photoMatch,photoPossible,PHOTOS-photoMatch-photoPossible);
        System.out.printf(Locale.ROOT,"Caixas=%d pequenas=%d analisadas=%d MATCH=%d POSSIBLE=%d sem=%d%n",
                nBoxes,nSkipped,nBoxes-nSkipped,nMatch,nPossible,nUnknown);
    }
}
